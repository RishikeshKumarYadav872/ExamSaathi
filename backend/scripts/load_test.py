"""Many students at the same moment: how long does everybody wait?

Run it inside the API container, because it creates its students directly in the database:

    docker compose exec -T api python - < backend/scripts/load_test.py

It is made for the fake Gemini of our CI. With a real key, every question would cost money.
Everything it creates is deleted at the end.
"""

import asyncio
import statistics
import time
import uuid
from collections import Counter

import httpx2
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_engine
from app.core.security import create_access_token
from app.evaluation.dataset import load_documents
from app.ingestion.chunk import split_pages
from app.ingestion.clean import clean_pages
from app.models import Document, User
from app.providers import embeddings
from app.repositories import chunks

API = "http://127.0.0.1:8000/api/v1"
STUDENTS = 100
QUESTIONS = [
    "How does an index make reading faster?",
    "What happens when processes wait for each other in a circle?",
    "Why is a transaction atomic?",
    "Which layer adds the port numbers?",
]
# The fake Gemini waits 3 seconds per call if it reads this word, like a slow real one.
SLOWLY = "Explain slowly what a deadlock is"


def create_students() -> dict[uuid.UUID, str]:
    documents = {n: split_pages(clean_pages(pages)) for n, pages in load_documents().items()}
    vectors = {n: embeddings.embed_passages([c.content for c in d]) for n, d in documents.items()}
    tokens = {}
    with Session(get_engine()) as session:
        for number in range(STUDENTS):
            user = User(email=f"load-{uuid.uuid4()}@example.com", password_hash="-", full_name="L")  # noqa: S106
            session.add(user)
            session.flush()
            for name, parts in documents.items():
                document = Document(
                    user_id=user.id,
                    display_name=name,
                    storage_key=f"{user.id}/{uuid.uuid4()}.pdf",
                    sha256=uuid.uuid4().hex * 2,
                    size_bytes=1,
                    mime_type="application/pdf",
                    page_count=len(parts) or 1,
                    status="completed",
                )
                session.add(document)
                session.flush()
                chunks.replace(session, document, parts, vectors[name])
            tokens[user.id] = create_access_token(user.id)
            if number % 20 == 19:
                session.commit()
        session.commit()
    return tokens


class Load:
    def __init__(self, client: httpx2.AsyncClient, tokens: list[str]) -> None:
        self.client = client
        self.tokens = tokens

    async def call(self, student: int, method: str, path: str, body: object = None) -> float:
        started = time.perf_counter()
        headers = {"Authorization": f"Bearer {self.tokens[student % len(self.tokens)]}"}
        reply = await self.client.request(method, API + path, json=body, headers=headers)
        self.statuses[reply.status_code] += 1
        return (time.perf_counter() - started) * 1000

    async def search(self, together: int, rounds: int) -> None:
        """Each of them searches again as soon as the last search is ready."""
        self.statuses: Counter[int] = Counter()

        async def one(student: int) -> list[float]:
            times = []
            for n in range(rounds):
                question = QUESTIONS[(student + n) % len(QUESTIONS)]
                body = {"question": question, "limit": 8}
                times.append(await self.call(student, "POST", "/search", body))
            return times

        started = time.perf_counter()
        times = sum(await asyncio.gather(*(one(s) for s in range(together))), [])
        per_second = len(times) / (time.perf_counter() - started)
        self.report(f"{together} search together", times, f"{per_second:.1f} searches/s")

    async def ask(self, together: int) -> None:
        """Many wait for an answer. Does a student who only opens a page have to wait too?"""
        self.statuses = Counter()
        asking = asyncio.gather(
            *(self.call(s, "POST", "/chat", {"question": SLOWLY}) for s in range(together))
        )
        await asyncio.sleep(0.5)
        others = []
        while not asking.done():
            others.append(await self.call(STUDENTS - 1, "GET", "/documents"))
            await asyncio.sleep(0.1)
        self.report(f"{together} ask together", await asking, str(dict(self.statuses)))
        self.report("   opening a page meanwhile", others)

    def report(self, name: str, times: list[float], more: str = "") -> None:
        ordered = sorted(times)
        p95 = ordered[min(len(ordered) - 1, round(0.95 * len(ordered)))]
        middle = statistics.median(ordered)
        print(f"{name:30} median {middle:7.0f} ms   p95 {p95:7.0f} ms   {more}", flush=True)


async def measure(tokens: list[str]) -> None:
    limits = httpx2.Limits(max_connections=None)
    async with httpx2.AsyncClient(timeout=120, limits=limits) as client:
        load = Load(client, tokens)
        await load.search(1, 5)
        for together, rounds in ((1, 30), (4, 15), (16, 5), (40, 3)):
            await load.search(together, rounds)
        for together in (10, 40, 80):
            await load.ask(together)


def main() -> None:
    if "fake" not in get_settings().gemini_base_url:
        raise SystemExit("This is only for the fake Gemini. A real one would cost money.")
    tokens = create_students()
    try:
        asyncio.run(measure(list(tokens.values())))
    finally:
        with Session(get_engine()) as session:
            session.execute(delete(User).where(User.id.in_(tokens)))
            session.commit()


if __name__ == "__main__":
    main()
