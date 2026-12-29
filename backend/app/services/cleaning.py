"""Removes what nobody needs any more. Runs every hour in the worker that has the files."""

from datetime import UTC, datetime, timedelta
from itertools import batched

import structlog
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.providers.storage import get_storage
from app.repositories import documents, refresh_tokens

logger = structlog.get_logger()

# An upload saves the file first and the database row a moment later. A file must be much older
# than that before a missing row means that something went wrong.
MIN_AGE = timedelta(days=1)
# A few files are left over after a crash. If it is most of them, something else is wrong, such
# as an old copy of the database, and deleting would destroy the only copy of students' files.
ALWAYS_NORMAL = 20
# How many files we look up in one query.
BATCH = 1000


def remove_unused_files() -> int:
    """Files without a document: the server crashed during an upload or a deletion."""
    storage = get_storage()
    old = storage.list_older_than(datetime.now(UTC) - MIN_AGE)
    known: set[str] = set()
    with Session(get_engine()) as session:
        for keys in batched(old, BATCH, strict=False):
            known |= documents.existing_storage_keys(session, keys)
    unused = [key for key in old if key not in known]
    if len(unused) > max(ALWAYS_NORMAL, len(old) // 2):
        logger.error("too_many_unused_files", unused=len(unused), files=len(old))
        return 0
    for key in unused:
        storage.delete(key)
    if unused:
        logger.warning("unused_files_deleted", count=len(unused))
    return len(unused)


def remove_expired_logins() -> int:
    """A login normally removes the old ones of the same student. Some never come back."""
    with Session(get_engine()) as session:
        count = refresh_tokens.delete_all_expired(session, datetime.now(UTC))
        session.commit()
    logger.info("expired_logins_deleted", count=count)
    return count
