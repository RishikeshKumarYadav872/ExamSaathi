"""How fast is keyword search, and does a GIN index help? python scripts/benchmark_keyword_search.py

It runs the app's own queries on the app's own tables, but in a temporary database, so your
data is safe. The words are real: the documentation inside our Python libraries.
"""

import random
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import psycopg
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.config import get_settings
from app.ingestion.words import split_words
from app.models import Base
from app.providers.embeddings import MODEL_NAME
from app.services.search import _by_keywords
from scripts.benchmark_vector_search import collect_texts

DATABASE = "keyword_benchmark"
TOTAL = 100_000
WORDS_PER_CHUNK = 150
QUESTIONS = 100
# How many chunks a student owns. The rest belongs to students with about 1,000 each.
STUDENTS = (300, 3_000, 15_000)


def fill(connection: psycopg.Connection, words: list[str]) -> list[uuid.UUID]:
    rng = random.Random(1)
    sizes = [*STUDENTS, *[1_000] * ((TOTAL - sum(STUDENTS)) // 1_000)]
    users = [uuid.UUID(int=rng.getrandbits(128)) for _ in sizes]
    cur = connection.cursor()
    vector = "[" + ",".join(f"{value:.4f}" for value in np.random.default_rng(1).random(384)) + "]"
    for user, size in zip(users, sizes, strict=True):
        document = uuid.uuid4()
        cur.execute(
            "INSERT INTO users (id, email, password_hash, full_name) VALUES (%s, %s, 'x', 'x')",
            (user, f"{user}@example.com"),
        )
        cur.execute(
            "INSERT INTO documents (id, user_id, display_name, sha256, storage_key, size_bytes,"
            " mime_type, page_count, status)"
            " VALUES (%s, %s, 'x.pdf', %s, %s, 1, 'application/pdf', 1, 'completed')",
            (document, user, document.hex * 2, document.hex),
        )
        columns = (
            "document_id, user_id, page_number, chunk_index, content, token_count, embedding,"
            " embedding_model, words"
        )
        with cur.copy(f"COPY document_chunks ({columns}) FROM STDIN") as copy:
            for index in range(size):
                start = rng.randrange(len(words) - WORDS_PER_CHUNK)
                part = words[start : start + WORDS_PER_CHUNK]
                copy.write_row(
                    (document, user, 1, index, " ".join(part), 200, vector, MODEL_NAME, part)
                )
    cur.execute("VACUUM ANALYZE document_chunks")
    return users[: len(STUDENTS)]


def run(session: Session, user: uuid.UUID, questions: list[str]) -> str:
    times = []
    for question in questions:
        started = time.perf_counter()
        found = _by_keywords(session, user, question, None, 30)
        times.append((time.perf_counter() - started) * 1000)
        assert found or not split_words(question)  # noqa: S101
    p50, p95 = np.percentile(times, [50, 95])
    return f"p50 {p50:6.1f} ms | p95 {p95:6.1f} ms"


def main() -> None:
    texts, questions = collect_texts()
    questions = questions[:QUESTIONS]
    words = [word for item in texts for word in split_words(item)]
    url = make_url(get_settings().database_url.get_secret_value())
    plain = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(plain, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {DATABASE}")
        admin.execute(f"CREATE DATABASE {DATABASE}")
    engine = create_engine(url.set(database=DATABASE))
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE EXTENSION vector"))
            Base.metadata.create_all(connection)
        target = url.set(drivername="postgresql", database=DATABASE)
        with psycopg.connect(target.render_as_string(hide_password=False), autocommit=True) as raw:
            users = fill(raw, words)
            print(f"{TOTAL} chunks, {len(set(words))} different words, {len(questions)} questions")
            for index in ("only the B-tree on user_id", "also a GIN index on words"):
                if "GIN" in index:
                    started = time.perf_counter()
                    raw.execute("CREATE INDEX words_gin ON document_chunks USING gin (words)")
                    seconds = time.perf_counter() - started
                    row = raw.execute(
                        "SELECT pg_size_pretty(pg_relation_size('words_gin'))"
                    ).fetchone()
                    print(f"GIN index: built in {seconds:.0f} s, size {row and row[0]}")
                    raw.execute("ANALYZE document_chunks")
                with Session(engine) as session:
                    for user, size in zip(users, STUDENTS, strict=True):
                        run(session, user, questions[:10])  # Fill the memory cache first.
                        print(f"{index:27} | {size:6} chunks | {run(session, user, questions)}")
    finally:
        engine.dispose()
        with psycopg.connect(plain, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {DATABASE} WITH (FORCE)")


if __name__ == "__main__":
    main()
