"""Makes an existing account an admin, who can see the evaluation pages.

    docker compose exec api python -m app.make_admin you@example.com

There is no button for this on purpose: only somebody with access to the server can do it.
"""

import sys

from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.repositories import users


def make_admin(session: Session, email: str) -> bool:
    user = users.get_by_email(session, email.strip().lower())
    if user is None:
        return False
    user.role = "admin"
    session.commit()
    return True


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.make_admin <email>")
    with Session(get_engine()) as session:
        found = make_admin(session, sys.argv[1])
    sys.exit(None if found else "There is no account with this email address.")


if __name__ == "__main__":
    main()
