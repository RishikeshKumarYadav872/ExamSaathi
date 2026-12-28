"""Compares exact vector search with an HNSW index: python scripts/benchmark_vector_search.py

Question: does an approximate index help when every search is limited to one student?

Vectors: real English texts (the documentation inside our Python libraries) are embedded with
our real model, then copied with small random changes until the table is large. Everything
happens in its own temporary database, so your data is safe.
"""

import inspect
import pkgutil
import random
import sys
import time
from importlib import import_module
from pathlib import Path

import numpy as np
import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from sqlalchemy import make_url

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings
from app.providers import embeddings

DATABASE = "vector_benchmark"
TOTAL = 100_000
REAL_TEXTS = 1_500
QUESTIONS = 100
TOP_K = 30
# How many chunks a student owns. 300 is about one book chapter; 15,000 is 50 books of 300.
STUDENTS = {1: 300, 2: 3_000, 3: 15_000}


def collect_texts() -> tuple[list[str], list[str]]:
    texts: dict[str, None] = {}
    for package in ("sqlalchemy", "numpy", "scipy", "sklearn", "fastapi", "celery", "asyncio"):
        root = import_module(package)
        for info in pkgutil.walk_packages(root.__path__, f"{package}.", onerror=lambda _: None):
            if any(part.startswith("_") or "test" in part for part in info.name.split(".")):
                continue
            try:
                module = import_module(info.name)
            except BaseException:  # noqa: S112 (optional parts of libraries may be missing)
                continue
            for _, member in inspect.getmembers(module):
                text = inspect.getdoc(member) if callable(member) else None
                if text and len(text) > 150:
                    texts[text[:300]] = None
    everything = list(texts)
    random.Random(1).shuffle(everything)
    chosen = everything[: REAL_TEXTS + QUESTIONS]
    # A question is the first sentence of a text that is itself not in the table.
    return chosen[QUESTIONS:], [text.split(".")[0][:200] for text in chosen[:QUESTIONS]]


def make_rows(real: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(1)
    vectors = real[rng.integers(0, len(real), TOTAL)]
    vectors = vectors + rng.normal(0, 0.015, vectors.shape)  # About 0.96 similar to the original.
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    owners = rng.integers(100, 180, TOTAL)
    order = rng.permutation(TOTAL)
    start = 0
    for student, count in STUDENTS.items():
        owners[order[start : start + count]] = student
        start += count
    # A document's chunks are saved together, so a student's rows lie close to each other.
    return vectors.astype(np.float32), np.sort(owners)


def run(cur: psycopg.Cursor, questions: np.ndarray, student: int) -> tuple[list[list[int]], str]:
    query = "SELECT id FROM chunks WHERE user_id = %s ORDER BY embedding <=> %s LIMIT %s"
    results, times = [], []
    for question in questions:
        started = time.perf_counter()
        # prepare=False: otherwise PostgreSQL may reuse an older plan, and we would measure
        # exact search while believing that it is HNSW.
        cur.execute(query, (student, question, TOP_K), prepare=False)
        results.append([row[0] for row in cur.fetchall()])
        times.append((time.perf_counter() - started) * 1000)
    cur.execute("EXPLAIN " + query, (student, questions[0], TOP_K), prepare=False)
    plan = "\n".join(row[0] for row in cur.fetchall())
    kind = "HNSW" if "hnsw" in plan else "exact"
    p50, p95 = np.percentile(times, [50, 95])
    return results, f"{kind:5} | p50 {p50:6.1f} ms | p95 {p95:6.1f} ms"


def recall(found: list[list[int]], exact: list[list[int]]) -> float:
    pairs = zip(found, exact, strict=True)
    return float(np.mean([len(set(f) & set(e)) / len(e) for f, e in pairs]))


def main() -> None:
    texts, questions = collect_texts()
    started = time.perf_counter()
    real = embeddings.embed_passages(texts)
    asked = np.stack([embeddings.embed_query(question) for question in questions])
    print(f"{len(texts)} real texts embedded in {time.perf_counter() - started:.0f} s")
    vectors, owners = make_rows(real)

    url = make_url(get_settings().database_url.get_secret_value()).set(drivername="postgresql")
    plain = url.render_as_string(hide_password=False)
    with psycopg.connect(plain, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {DATABASE}")
        admin.execute(f"CREATE DATABASE {DATABASE}")
    try:
        target = url.set(database=DATABASE).render_as_string(hide_password=False)
        with psycopg.connect(target, autocommit=True) as connection:
            measure(connection, vectors, owners, asked)
    finally:
        with psycopg.connect(plain, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {DATABASE} WITH (FORCE)")


def fill(cur: psycopg.Cursor, vectors: np.ndarray, owners: np.ndarray) -> None:
    rng = random.Random(1)
    words = [f"{rng.getrandbits(28):x}" for _ in range(5000)]
    with cur.copy("COPY chunks (user_id, content, embedding) FROM STDIN") as copy:
        for vector, owner in zip(vectors, owners, strict=True):
            content = " ".join(rng.choices(words, k=180))
            copy.write_row((int(owner), content, Vector(vector).to_text()))
    cur.execute("CREATE INDEX ON chunks (user_id)")
    cur.execute("VACUUM ANALYZE chunks")


def measure(
    connection: psycopg.Connection, vectors: np.ndarray, owners: np.ndarray, asked: np.ndarray
) -> None:
    connection.execute("CREATE EXTENSION vector")
    register_vector(connection)
    cur = connection.cursor()  # After registering: a cursor copies the known types.
    cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    version = cur.fetchone()
    print(f"pgvector {version and version[0]}, {TOTAL} chunks, top {TOP_K}\n")

    exact: dict[int, list[list[int]]] = {}
    for storage in ("EXTERNAL", "PLAIN"):
        cur.execute("DROP TABLE IF EXISTS chunks")
        cur.execute(
            "CREATE TABLE chunks (id serial PRIMARY KEY, user_id int, content text,"
            f" embedding vector(384) STORAGE {storage})"
        )
        fill(cur, vectors, owners)
        for student, count in STUDENTS.items():
            run(cur, asked[:10], student)  # Fill the memory cache first.
            exact[student], line = run(cur, asked, student)
            print(f"no HNSW, vectors {storage:8} | {count:6} chunks | {line}")

    def insert_time() -> float:
        started = time.perf_counter()
        with connection.transaction(force_rollback=True):
            cur.executemany(
                "INSERT INTO chunks (user_id, content, embedding) VALUES (9, 'x', %s)",
                [(vector,) for vector in vectors[:1000]],
            )
        return time.perf_counter() - started

    before = insert_time()
    started = time.perf_counter()
    cur.execute("SET maintenance_work_mem = '1GB'")
    # Several processes would need more shared memory than Docker allows by default.
    cur.execute("SET max_parallel_maintenance_workers = 0")
    cur.execute("CREATE INDEX chunks_hnsw ON chunks USING hnsw (embedding vector_cosine_ops)")
    print(f"\nHNSW index built in {time.perf_counter() - started:.0f} s", end="")
    cur.execute("SELECT pg_size_pretty(pg_relation_size('chunks_hnsw'))")
    size = cur.fetchone()
    print(f", size {size and size[0]}")
    print(f"saving 1,000 chunks: {before:.1f} s without HNSW, {insert_time():.1f} s with it\n")
    cur.execute("ANALYZE chunks")

    for student, count in STUDENTS.items():
        found, line = run(cur, asked, student)
        print(
            f"HNSW exists, PostgreSQL chooses  | {count:6} chunks | {line}"
            f" | recall {recall(found, exact[student]):.3f}"
            f" | results {np.mean([len(f) for f in found]):.1f}"
        )
    cur.execute("SHOW hnsw.iterative_scan")
    default = cur.fetchone()
    cur.execute("SET enable_seqscan = off")
    cur.execute("SET enable_bitmapscan = off")
    cur.execute("SET enable_sort = off")
    for mode in ("off", "strict_order", "relaxed_order"):
        cur.execute(f"SET hnsw.iterative_scan = {mode}")
        for student, count in STUDENTS.items():
            found, line = run(cur, asked, student)
            print(
                f"HNSW forced, scan {mode:13} | {count:6} chunks | {line}"
                f" | recall {recall(found, exact[student]):.3f}"
                f" | results {np.mean([len(f) for f in found]):.1f}"
            )
    print(f"\ndefault iterative scan: {default and default[0]}")


if __name__ == "__main__":
    main()
