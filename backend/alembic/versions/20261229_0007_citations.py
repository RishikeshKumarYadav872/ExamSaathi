"""Add citations, and the results "partial" and "conflict".

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS_RULE = "ck_messages_answer_status_valid"


def upgrade() -> None:
    op.drop_constraint(op.f(STATUS_RULE), "messages", type_="check")
    op.create_check_constraint(
        op.f(STATUS_RULE),
        "messages",
        "answer_status IN ('answered', 'partial', 'conflict', 'not_found')",
    )
    op.add_column("messages", sa.Column("understood_as", sa.String(), nullable=True))
    op.create_check_constraint(
        op.f("ck_messages_understood_if_question"),
        "messages",
        "role = 'user' OR understood_as IS NULL",
    )
    op.create_table(
        "message_citations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("document_name", sa.String(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("excerpt", sa.String(), nullable=True),
        sa.CheckConstraint("position > 0", name=op.f("ck_message_citations_position_positive")),
        sa.CheckConstraint(
            "page_number > 0", name=op.f("ck_message_citations_page_number_positive")
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_message_citations_message_id_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_message_citations_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_citations")),
        sa.UniqueConstraint(
            "message_id", "position", name=op.f("uq_message_citations_message_id_position")
        ),
    )
    op.create_index(op.f("ix_message_citations_document_id"), "message_citations", ["document_id"])


def downgrade() -> None:
    op.drop_table("message_citations")
    op.drop_constraint(op.f("ck_messages_understood_if_question"), "messages", type_="check")
    op.drop_column("messages", "understood_as")
    op.drop_constraint(op.f(STATUS_RULE), "messages", type_="check")
    # The older version knows only two results.
    op.execute(
        "UPDATE messages SET answer_status = 'answered'"
        " WHERE answer_status IN ('partial', 'conflict')"
    )
    op.create_check_constraint(
        op.f(STATUS_RULE), "messages", "answer_status IN ('answered', 'not_found')"
    )
