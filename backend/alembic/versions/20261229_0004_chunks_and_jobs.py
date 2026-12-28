"""Create document_chunks and processing_jobs.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE = sa.text("status IN ('pending', 'processing')")


def upgrade() -> None:
    op.add_column("documents", sa.Column("error_code", sa.String(), nullable=True))
    op.add_column("documents", sa.Column("pages_with_text", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_documents_error_if_failed"),
        "documents",
        "(status = 'failed') = (error_code IS NOT NULL)",
    )
    op.create_unique_constraint(op.f("uq_documents_id_user_id"), "documents", ["id", "user_id"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
        sa.ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            name=op.f("fk_document_chunks_document_id_user_id_documents"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "document_id", "chunk_index", name=op.f("uq_document_chunks_document_id_chunk_index")
        ),
        sa.CheckConstraint(
            "page_number >= 1", name=op.f("ck_document_chunks_page_number_positive")
        ),
        sa.CheckConstraint(
            "chunk_index >= 0", name=op.f("ck_document_chunks_chunk_index_not_negative")
        ),
        sa.CheckConstraint(
            "token_count BETWEEN 1 AND 510", name=op.f("ck_document_chunks_token_count_fits_model")
        ),
    )
    op.create_index(
        op.f("ix_document_chunks_user_id_document_id"),
        "document_chunks",
        ["user_id", "document_id"],
    )

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(), nullable=True),
        sa.Column(
            "next_check_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_processing_jobs")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_processing_jobs_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name=op.f("ck_processing_jobs_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)",
            name=op.f("ck_processing_jobs_error_if_failed"),
        ),
    )
    op.create_index(
        "uq_processing_jobs_active_document",
        "processing_jobs",
        ["document_id"],
        unique=True,
        postgresql_where=ACTIVE,
    )
    op.create_index(
        "ix_processing_jobs_active_next_check_at",
        "processing_jobs",
        ["next_check_at"],
        postgresql_where=ACTIVE,
    )
    op.create_index(op.f("ix_processing_jobs_document_id"), "processing_jobs", ["document_id"])

    # Documents uploaded before this version are waiting, but nothing would start them.
    op.execute(
        "INSERT INTO processing_jobs (document_id)"
        " SELECT id FROM documents WHERE status = 'pending'"
    )


def downgrade() -> None:
    op.drop_table("processing_jobs")
    op.drop_table("document_chunks")
    op.drop_constraint(op.f("uq_documents_id_user_id"), "documents", type_="unique")
    op.drop_constraint(op.f("ck_documents_error_if_failed"), "documents", type_="check")
    op.drop_column("documents", "pages_with_text")
    op.drop_column("documents", "error_code")
