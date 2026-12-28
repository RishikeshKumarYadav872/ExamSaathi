"""Add embeddings to document_chunks.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Old chunks have no vectors, and a migration should not run an AI model for hours. The
    # PDFs are still stored, so the worker processes these documents again.
    op.execute("DELETE FROM document_chunks")
    op.execute(
        "INSERT INTO processing_jobs (document_id)"
        " SELECT id FROM documents WHERE status = 'completed'"
    )
    op.execute(
        "UPDATE documents SET status = 'pending', pages_with_text = NULL WHERE status = 'completed'"
    )
    op.add_column("document_chunks", sa.Column("embedding", Vector(384), nullable=False))
    # PostgreSQL normally moves big values out of the row, and then every comparison has to
    # fetch the vector from another place. Inside the row, search was 2 to 7 times faster
    # (scripts/benchmark_vector_search.py).
    op.execute("ALTER TABLE document_chunks ALTER COLUMN embedding SET STORAGE PLAIN")
    op.add_column("document_chunks", sa.Column("embedding_model", sa.String(), nullable=False))


def downgrade() -> None:
    op.drop_column("document_chunks", "embedding_model")
    op.drop_column("document_chunks", "embedding")
