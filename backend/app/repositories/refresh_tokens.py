"""Database queries for refresh tokens."""

import uuid
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.orm import Session

from app.models import RefreshToken


def get_by_hash(session: Session, token_hash: str) -> RefreshToken | None:
    query = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    # populate_existing: always show what is in the database now, not a remembered copy.
    return session.scalars(query.execution_options(populate_existing=True)).one_or_none()


def revoke_family(session: Session, family_id: uuid.UUID, now: datetime) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def revoke_all(session: Session, user_id: uuid.UUID, now: datetime) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def delete_all_expired(session: Session, now: datetime) -> int:
    """Of all users. Only for the worker."""
    result = session.execute(delete(RefreshToken).where(RefreshToken.expires_at <= now))
    return cast(CursorResult[Any], result).rowcount


def delete_expired(session: Session, user_id: uuid.UUID, now: datetime) -> None:
    session.execute(
        delete(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.expires_at <= now)
    )
