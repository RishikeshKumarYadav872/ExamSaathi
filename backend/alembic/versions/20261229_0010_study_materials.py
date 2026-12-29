"""Add study material, and the chapters of a document.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("chapters", postgresql.JSONB(), nullable=True))
    op.create_table(
        "study_materials",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("topic", sa.String(), nullable=True),
        sa.Column("first_page", sa.Integer(), nullable=True),
        sa.Column("last_page", sa.Integer(), nullable=True),
        sa.Column("question_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), server_default="pending", nullable=False),
        sa.Column("error_code", sa.String(), nullable=True),
        sa.Column("plan", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("steps_done", sa.Integer(), server_default="0", nullable=False),
        sa.Column("steps_total", sa.Integer(), server_default="1", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "next_check_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(kind = 'comparison') = (topic IS NOT NULL)",
            name=op.f("ck_study_materials_topic_if_comparison"),
        ),
        sa.CheckConstraint(
            "(kind IN ('important_questions', 'short_answer', 'multiple_choice', 'flashcards'))"
            " = (question_count IS NOT NULL)",
            name=op.f("ck_study_materials_count_if_questions"),
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)",
            name=op.f("ck_study_materials_error_if_failed"),
        ),
        sa.CheckConstraint(
            "kind IN ('overview', 'chapters', 'notes', 'important_questions', 'short_answer',"
            " 'multiple_choice', 'flashcards', 'comparison')",
            name=op.f("ck_study_materials_kind_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name=op.f("ck_study_materials_status_valid"),
        ),
        sa.CheckConstraint(
            "(first_page IS NULL) = (last_page IS NULL) AND first_page >= 1"
            " AND last_page >= first_page",
            name=op.f("ck_study_materials_pages_valid"),
        ),
        sa.CheckConstraint(
            "steps_done BETWEEN 0 AND steps_total", name=op.f("ck_study_materials_steps_valid")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_study_materials_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_study_materials")),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_study_materials_id_user_id")),
    )
    op.create_index(
        "ix_study_materials_active_next_check_at",
        "study_materials",
        ["next_check_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('pending', 'processing')"),
    )
    op.create_index(
        op.f("ix_study_materials_user_id_created_at"),
        "study_materials",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "study_material_documents",
        sa.Column("material_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id", "user_id"],
            ["documents.id", "documents.user_id"],
            name=op.f("fk_study_material_documents_document_id_user_id_documents"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["material_id", "user_id"],
            ["study_materials.id", "study_materials.user_id"],
            name=op.f("fk_study_material_documents_material_id_user_id_study_materials"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "material_id", "document_id", name=op.f("pk_study_material_documents")
        ),
    )
    op.create_index(
        op.f("ix_study_material_documents_document_id_user_id"),
        "study_material_documents",
        ["document_id", "user_id"],
        unique=False,
    )
    op.create_table(
        "study_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("material_id", sa.Uuid(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("section", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["material_id"],
            ["study_materials.id"],
            name=op.f("fk_study_items_material_id_study_materials"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_study_items")),
        sa.UniqueConstraint(
            "material_id", "step", "position", name=op.f("uq_study_items_material_id_step_position")
        ),
    )


def downgrade() -> None:
    op.drop_table("study_items")
    op.drop_table("study_material_documents")
    op.drop_table("study_materials")
    op.drop_column("documents", "chapters")
