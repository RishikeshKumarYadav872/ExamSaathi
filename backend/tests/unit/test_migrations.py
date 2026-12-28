from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

CONFIG = Config(str(Path(__file__).parents[2] / "alembic.ini"))


def test_there_is_exactly_one_latest_migration() -> None:
    """Two would mean that two branches added migrations without merging them."""
    assert len(ScriptDirectory.from_config(CONFIG).get_heads()) == 1


def test_migrations_produce_sql_without_a_database(capsys: pytest.CaptureFixture[str]) -> None:
    command.upgrade(CONFIG, "head", sql=True)
    sql = capsys.readouterr().out
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert "CREATE TABLE users" in sql
