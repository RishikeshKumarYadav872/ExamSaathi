import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.integration.conftest import ALEMBIC

pytestmark = pytest.mark.integration


def test_models_match_the_migrated_database() -> None:
    """Fails if someone changes a model and forgets to write the migration."""
    command.check(ALEMBIC)


def test_migrations_can_be_undone_and_applied_again() -> None:
    command.downgrade(ALEMBIC, "base")
    command.upgrade(ALEMBIC, "head")


def test_vectors_are_stored_inside_the_row(session: Session) -> None:
    """Otherwise search is several times slower. The model check above does not see this."""
    query = "SELECT attstorage FROM pg_attribute WHERE attrelid = 'document_chunks'::regclass"
    assert session.scalar(text(query + " AND attname = 'embedding'")) == "p"
