"""Enable the three fictional student sign-ins in a dedicated demo database."""

from getpass import getpass
from os import getenv

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.auth import passwords
from app.core.config import Settings
from app.core.database import build_engine
from app.core.identity import User, UserSession
from app.seed_development import DEMO_STUDENTS, seed


def main() -> None:
    password = getenv("LECTURER_AGENT_STUDENT_DEMO_PASSWORD") or getpass("Choose a local student demo password (12–128 characters): ")
    if not 12 <= len(password) <= 128:
        raise SystemExit("Choose a password between 12 and 128 characters.")
    if not getenv("LECTURER_AGENT_DATABASE_URL"):
        raise SystemExit("Set a dedicated demo database with LECTURER_AGENT_DATABASE_URL first.")
    engine = build_engine(Settings().database_url)
    try:
        with Session(engine) as db:
            seed(db)
            for email, name in DEMO_STUDENTS:
                account = db.scalar(select(User).where(User.email == email))
                if account is None or account.role != "student" or not account.is_active or account.display_name != name:
                    raise SystemExit("Expected an active fictional student account in this demo database.")
                account.password_hash = passwords.hash(password)
                db.execute(delete(UserSession).where(UserSession.user_id == account.id))
            db.commit()
    finally:
        engine.dispose()
    print("Fictional student sign-ins enabled: " + ", ".join(email for email, _ in DEMO_STUDENTS))


if __name__ == "__main__":
    main()
