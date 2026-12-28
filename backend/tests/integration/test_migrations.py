import pytest
from alembic import command

from tests.integration.conftest import ALEMBIC

pytestmark = pytest.mark.integration


def test_models_match_the_migrated_database() -> None:
    """Fails if someone changes a model and forgets to write the migration."""
    command.check(ALEMBIC)


def test_migrations_can_be_undone_and_applied_again() -> None:
    command.downgrade(ALEMBIC, "base")
    command.upgrade(ALEMBIC, "head")
