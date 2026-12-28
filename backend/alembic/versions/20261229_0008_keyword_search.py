"""Add the words of each chunk, for keyword search.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

from app.ingestion.words import split_words

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BATCH = 1000


def upgrade() -> None:
    op.add_column("document_chunks", sa.Column("words", postgresql.ARRAY(sa.Text()), nullable=True))
    if not context.is_offline_mode():  # Offline only prints SQL, so there is nothing to read.
        _fill()
    op.alter_column("document_chunks", "words", nullable=False)


def _fill() -> None:
    """The words come from the stored text, so no PDF has to be processed again."""
    connection = op.get_bind()
    read = sa.text("SELECT id, content FROM document_chunks WHERE words IS NULL LIMIT :batch")
    write = sa.text("UPDATE document_chunks SET words = :words WHERE id = :id")
    while rows := connection.execute(read, {"batch": BATCH}).all():
        connection.execute(write, [{"id": id_, "words": split_words(text)} for id_, text in rows])


def downgrade() -> None:
    op.drop_column("document_chunks", "words")
