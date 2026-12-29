"""Keep answers from the web apart from answers from documents.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MESSAGE_CHECKS = {
    "mode_valid": "mode IN ('document_only', 'document_web')",
    "mode_if_question": "(role = 'user') = (mode IS NOT NULL)",
    "source_type_valid": "source_type IN ('documents', 'web')",
    "source_type_if_answer": "(role = 'assistant') = (source_type IS NOT NULL)",
    "web_fields_if_web": (
        "(source_type IS NOT DISTINCT FROM 'web') = (web_answer_to IS NOT NULL)"
        " AND (source_type IS NOT DISTINCT FROM 'web') = (web_query IS NOT NULL)"
    ),
}
ONE_KIND_OF_SOURCE = (
    "source_type = 'documents' AND document_name IS NOT NULL AND page_number IS NOT NULL"
    " AND url IS NULL AND title IS NULL"
    " OR source_type = 'web' AND url IS NOT NULL AND title IS NOT NULL"
    " AND excerpt IS NOT NULL AND document_id IS NULL AND document_name IS NULL"
    " AND page_number IS NULL"
)


def upgrade() -> None:
    op.add_column("messages", sa.Column("mode", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("source_type", sa.String(), nullable=True))
    op.add_column("messages", sa.Column("web_answer_to", sa.Uuid(), nullable=True))
    op.add_column("messages", sa.Column("web_query", sa.String(), nullable=True))
    # Until now there was only one mode and one source.
    op.execute("UPDATE messages SET mode = 'document_only' WHERE role = 'user'")
    op.execute("UPDATE messages SET source_type = 'documents' WHERE role = 'assistant'")
    for name, rule in MESSAGE_CHECKS.items():
        op.create_check_constraint(op.f(f"ck_messages_{name}"), "messages", rule)
    op.create_unique_constraint(
        op.f("uq_messages_id_source_type"), "messages", ["id", "source_type"]
    )
    op.create_unique_constraint(op.f("uq_messages_web_answer_to"), "messages", ["web_answer_to"])
    op.create_foreign_key(
        op.f("fk_messages_web_answer_to_messages"),
        "messages",
        "messages",
        ["web_answer_to"],
        ["id"],
        ondelete="CASCADE",
    )

    op.add_column(
        "message_citations",
        sa.Column("source_type", sa.String(), server_default="documents", nullable=False),
    )
    op.alter_column("message_citations", "source_type", server_default=None)
    op.add_column("message_citations", sa.Column("url", sa.String(), nullable=True))
    op.add_column("message_citations", sa.Column("title", sa.String(), nullable=True))
    op.alter_column("message_citations", "document_name", nullable=True)
    op.alter_column("message_citations", "page_number", nullable=True)
    op.create_check_constraint(
        op.f("ck_message_citations_one_kind_of_source"), "message_citations", ONE_KIND_OF_SOURCE
    )
    op.drop_constraint(
        op.f("fk_message_citations_message_id_messages"), "message_citations", type_="foreignkey"
    )
    op.create_foreign_key(
        op.f("fk_message_citations_message_id_source_type_messages"),
        "message_citations",
        "messages",
        ["message_id", "source_type"],
        ["id", "source_type"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    # The older version would show web answers as if they came from the documents.
    op.execute("DELETE FROM messages WHERE source_type = 'web'")
    op.drop_constraint(
        op.f("fk_message_citations_message_id_source_type_messages"),
        "message_citations",
        type_="foreignkey",
    )
    op.create_foreign_key(
        op.f("fk_message_citations_message_id_messages"),
        "message_citations",
        "messages",
        ["message_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        op.f("ck_message_citations_one_kind_of_source"), "message_citations", type_="check"
    )
    op.alter_column("message_citations", "page_number", nullable=False)
    op.alter_column("message_citations", "document_name", nullable=False)
    for column in ("title", "url", "source_type"):
        op.drop_column("message_citations", column)

    op.drop_constraint(op.f("fk_messages_web_answer_to_messages"), "messages", type_="foreignkey")
    op.drop_constraint(op.f("uq_messages_web_answer_to"), "messages", type_="unique")
    op.drop_constraint(op.f("uq_messages_id_source_type"), "messages", type_="unique")
    for name in MESSAGE_CHECKS:
        op.drop_constraint(op.f(f"ck_messages_{name}"), "messages", type_="check")
    for column in ("web_query", "web_answer_to", "source_type", "mode"):
        op.drop_column("messages", column)
