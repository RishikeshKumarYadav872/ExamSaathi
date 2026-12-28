"""Rules for user profiles."""

from typing import Any

from sqlalchemy.orm import Session

from app.models import User


def update_profile(session: Session, user: User, changes: dict[str, Any]) -> User:
    """Apply changes. The API schema decides which fields a user may change."""
    for field, value in changes.items():
        setattr(user, field, value)
    session.commit()
    return user
