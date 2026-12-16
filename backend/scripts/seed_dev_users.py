"""Create the dev ADMIN and USER accounts. Refuses to run unless ENVIRONMENT=dev.

Usage (from backend/):           python -m scripts.seed_dev_users
Usage (Docker):  docker compose exec backend python -m scripts.seed_dev_users
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import User, UserRole

# Known password: acceptable ONLY because this script never runs outside dev.
DEV_PASSWORD = "password123"
DEV_USERS = {
    "admin@amalitech.com": UserRole.ADMIN,
    "user@amalitech.com": UserRole.USER,
}


class SeedRefusedError(RuntimeError):
    """Raised when the seed script is run outside the dev environment."""


def seed_dev_users(db: Session, environment: str) -> list[str]:
    """Create missing dev users and return their emails. Existing users are left untouched."""
    if environment != "dev":
        raise SeedRefusedError(f"Refusing to seed dev users: ENVIRONMENT is '{environment}'.")
    existing = set(db.scalars(select(User.email).where(User.email.in_(DEV_USERS))))
    created = [email for email in DEV_USERS if email not in existing]
    for email in created:
        db.add(User(email=email, password_hash=hash_password(DEV_PASSWORD), role=DEV_USERS[email]))
    db.commit()
    return created


def main() -> None:
    with SessionLocal() as db:
        created = seed_dev_users(db, get_settings().environment)
    print(f"Created: {', '.join(created)}" if created else "Dev users already exist; nothing to do.")


if __name__ == "__main__":
    main()
