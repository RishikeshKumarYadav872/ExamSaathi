import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_engine
from tests.integration.conftest import ALEMBIC

pytestmark = pytest.mark.integration

OLD_CHUNKS = """
WITH new_user AS (
    INSERT INTO users (email, password_hash, full_name) VALUES ('a@example.com', 'x', 'Asha')
    RETURNING id
), new_document AS (
    INSERT INTO documents
        (user_id, display_name, storage_key, sha256, size_bytes, mime_type, page_count, status)
    SELECT id, 'a.pdf', 'key', repeat('a', 64), 1, 'application/pdf', 1, 'completed' FROM new_user
    RETURNING id, user_id
)
INSERT INTO document_chunks
    (document_id, user_id, page_number, chunk_index, content, token_count, embedding,
     embedding_model)
SELECT id, user_id, 1, number, 'What is error E-' || number || '?', 5,
       array_fill(0.1, ARRAY[384])::vector, 'any'
FROM new_document, generate_series(0, 2499) AS number
"""


def test_models_match_the_migrated_database() -> None:
    """Fails if someone changes a model and forgets to write the migration."""
    command.check(ALEMBIC)


def test_migrations_can_be_undone_and_applied_again() -> None:
    command.downgrade(ALEMBIC, "base")
    command.upgrade(ALEMBIC, "head")


def test_old_chunks_get_their_words(session: Session) -> None:
    command.downgrade(ALEMBIC, "0007")
    try:
        with get_engine().begin() as connection:
            connection.execute(text(OLD_CHUNKS))
    finally:
        command.upgrade(ALEMBIC, "head")
    rows = session.execute(text("SELECT chunk_index, words FROM document_chunks")).all()
    assert len(rows) == 2500  # More than one batch.
    assert all(words == ["error", "e", str(index)] for index, words in rows)


OLD_CHAT = """
WITH new_user AS (
    INSERT INTO users (email, password_hash, full_name) VALUES ('a@example.com', 'x', 'Asha')
    RETURNING id
), chat AS (
    INSERT INTO conversations (user_id, title) SELECT id, 'Chat' FROM new_user RETURNING id
), question AS (
    INSERT INTO messages (conversation_id, position, role, content)
    SELECT id, 1, 'user', 'Why?' FROM chat
), answer AS (
    INSERT INTO messages (conversation_id, position, role, content, answer_status)
    SELECT id, 2, 'assistant', 'Because. [1]', 'answered' FROM chat RETURNING id
)
INSERT INTO message_citations (message_id, position, document_name, page_number)
SELECT id, 1, 'a.pdf', 3 FROM answer
"""
WEB_ANSWER = """
WITH answer AS (
    INSERT INTO messages (conversation_id, position, role, content, answer_status, source_type,
                          web_answer_to, web_query)
    SELECT conversation_id, 3, 'assistant', 'Web. [1]', 'answered', 'web', id, 'Why?'
    FROM messages WHERE position = 2
    RETURNING id
)
INSERT INTO message_citations (message_id, position, source_type, url, title, excerpt)
SELECT id, 1, 'web', 'https://a.example/', 'A', 'Web' FROM answer
"""


def test_old_chats_get_their_source_and_the_old_version_never_sees_web_answers(
    session: Session,
) -> None:
    def run(statement: str) -> None:
        with get_engine().begin() as connection:
            connection.execute(text(statement))

    command.downgrade(ALEMBIC, "0008")
    try:
        run(OLD_CHAT)
        command.upgrade(ALEMBIC, "head")
        query = text("SELECT mode, source_type, web_answer_to FROM messages ORDER BY position")
        assert session.execute(query).all() == [
            ("document_only", None, None),
            (None, "documents", None),
        ]
        citation = text("SELECT source_type, document_name, page_number FROM message_citations")
        assert session.execute(citation).all() == [("documents", "a.pdf", 3)]
        session.rollback()
        run(WEB_ANSWER)
        command.downgrade(ALEMBIC, "0008")
        # It would show the web answer as if it came from the documents.
        contents = session.scalars(text("SELECT content FROM messages ORDER BY position")).all()
        assert contents == ["Why?", "Because. [1]"]
        assert session.scalar(text("SELECT count(*) FROM message_citations")) == 1
        session.rollback()
    finally:
        command.upgrade(ALEMBIC, "head")


def test_vectors_are_stored_inside_the_row(session: Session) -> None:
    """Otherwise search is several times slower. The model check above does not see this."""
    query = "SELECT attstorage FROM pg_attribute WHERE attrelid = 'document_chunks'::regclass"
    assert session.scalar(text(query + " AND attname = 'embedding'")) == "p"
