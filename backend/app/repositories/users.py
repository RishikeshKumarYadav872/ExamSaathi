"""Database queries for users. No business rules here."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User


def get(session: Session, user_id: uuid.UUID) -> User | None:
    return session.get(User, user_id)


def get_by_email(session: Session, email: str) -> User | None:
    return session.scalars(select(User).where(User.email == email)).one_or_none()


def get_locked(session: Session, user_id: uuid.UUID) -> User | None:
    """Load the user and make other transactions that ask for the same lock wait."""
    # key_share=True still lets other tables add rows that point to this user.
    query = select(User).where(User.id == user_id).with_for_update(key_share=True)
    return session.scalars(query.execution_options(populate_existing=True)).one_or_none()
