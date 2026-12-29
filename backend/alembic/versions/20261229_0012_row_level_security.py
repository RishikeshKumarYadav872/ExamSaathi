"""Let PostgreSQL itself keep students apart (Row-Level Security).

Every request of a student runs with the role "examsaathi_student", which sees only rows of the
student in the setting "app.student_id". See act_as() in app/core/database.py. The owner of the
tables is not limited: the login needs to find any account, and the workers any job.

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "examsaathi_student"
# Empty means nobody: then no row fits, and nothing is visible.
ME = "nullif(current_setting('app.student_id', true), '')::uuid"
IS_ADMIN = "EXISTS (SELECT 1 FROM users WHERE users.role = 'admin')"  # Only my own row is visible.


def _inside(parent: str, column: str) -> str:
    """Visible if the parent is visible. The rule of the parent table applies in here too."""
    return f"EXISTS (SELECT 1 FROM {parent} AS parent WHERE parent.id = {column})"  # noqa: S608


# Table: which rows, and what a request may do with them.
RULES = {
    # Not the email, the role or is_active: no request can make somebody an admin.
    "users": (f"id = {ME}", "SELECT, UPDATE (full_name, allow_web_search, password_hash)"),
    "refresh_tokens": (f"user_id = {ME}", "SELECT, INSERT, UPDATE"),
    "documents": (f"user_id = {ME}", "SELECT, INSERT, UPDATE, DELETE"),
    # Only the worker writes chunks. Deleting a document deletes them with the owner's rights.
    "document_chunks": (f"user_id = {ME}", "SELECT"),
    "processing_jobs": (
        _inside("documents", "processing_jobs.document_id"),
        "SELECT, INSERT, UPDATE",
    ),
    "conversations": (f"user_id = {ME}", "SELECT, INSERT, UPDATE, DELETE"),
    "messages": (_inside("conversations", "messages.conversation_id"), "SELECT, INSERT"),
    "message_citations": (
        _inside("messages", "message_citations.message_id"),
        "SELECT, INSERT, UPDATE",
    ),
    "study_materials": (f"user_id = {ME}", "SELECT, INSERT, UPDATE, DELETE"),
    "study_material_documents": (f"user_id = {ME}", "SELECT, INSERT"),
    "study_items": (_inside("study_materials", "study_items.material_id"), "SELECT"),
    # These belong to nobody.
    "evaluation_runs": (IS_ADMIN, "SELECT, INSERT, UPDATE"),
    "evaluation_results": (IS_ADMIN, "SELECT"),
}


def upgrade() -> None:
    # A role belongs to the whole server, so another database may have created it already.
    # Nobody can log in with it. We only switch to it.
    op.execute(f"""
        DO $$ BEGIN
            CREATE ROLE {ROLE} NOLOGIN;
        EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
        END $$
    """)
    op.execute(f"GRANT {ROLE} TO CURRENT_USER")
    for table, (rows, rights) in RULES.items():
        op.execute(f"GRANT {rights} ON {table} TO {ROLE}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # For reading, changing and deleting, and also for what a new or changed row may be.
        op.execute(
            f"CREATE POLICY own_rows ON {table} TO {ROLE} USING ({rows}) WITH CHECK ({rows})"
        )


def downgrade() -> None:
    # The role stays, because another database on the same server may use it.
    for table in RULES:
        op.execute(f"DROP POLICY own_rows ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {ROLE}")
