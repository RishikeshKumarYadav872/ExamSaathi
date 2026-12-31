"""Rules for user profiles."""

import uuid
from typing import Any

import structlog
from sqlalchemy.orm import Session

from app.core import security
from app.core.database import get_engine
from app.core.errors import AppError
from app.models import User
from app.repositories import documents, users
from app.services.documents import delete_file

logger = structlog.get_logger()


def update_profile(session: Session, user: User, changes: dict[str, Any]) -> User:
    """Apply changes. The API schema decides which fields a user may change."""
    for field, value in changes.items():
        setattr(user, field, value)
    session.commit()
    return user


def delete_account(user_id: uuid.UUID, password: str) -> None:
    """Delete the student with all documents, chats and study material. Nobody can undo this.

    It has its own session: the database does not let a normal request delete an account, not
    even one's own. So a mistake anywhere else in the code can never do it.
    """
    with Session(get_engine()) as session:
        # Locked first, so that no upload or password change happens in between.
        user = users.get_locked(session, user_id)
        if not security.verify_password(password, user.password_hash if user else None) or not user:
            logger.warning("account_deletion_refused", user_id=str(user_id))
            raise AppError("WRONG_PASSWORD", "Your password is not correct.", 403)
        storage_keys = documents.list_storage_keys(session, user_id)
        session.delete(user)  # The database deletes all that belongs to it.
        session.commit()
    # Only now. If we crash here, the hourly cleaning finds the files.
    for key in storage_keys:
        delete_file(key)
    logger.info("account_deleted", user_id=str(user_id), documents=len(storage_keys))
