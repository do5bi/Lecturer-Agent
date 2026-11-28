from getpass import getpass
from os import getenv

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import passwords
from app.core.config import Settings
from app.core.database import build_engine
from app.core.identity import User
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective


DEV_EMAIL = "lecturer@example.test"
DEMO_COURSE_ID = "e754415e-a437-4a88-bb25-11b7347643f5"
TOPICS = (
    ("Network Fundamentals", "Compare network topologies and describe each device's role."),
    ("Binary Numbers", "Convert binary octets and use bitwise operations on addresses."),
    ("IPv4 Addressing", "Read IPv4 notation and identify private and public ranges."),
    ("Subnet Masks", "Relate prefix length to the network and host portions."),
    ("Subnetting", "Calculate usable ranges, broadcast addresses, and subnet boundaries."),
    ("Routing", "Explain how routers use destination prefixes and routing tables."),
    ("Network Security", "Describe defensive segmentation and basic access controls."),
)
OBJECTIVES = (
    "Calculate IPv4 network addresses, broadcast addresses, and usable host ranges.",
    "Select a prefix length that supports a given number of hosts.",
    "Explain how subnetting supports design and routing decisions.",
)


def seed(db: Session) -> None:
    lecturer = db.scalar(select(User).where(User.email == DEV_EMAIL))
    if lecturer is None:
        password = getenv("LECTURER_AGENT_DEV_PASSWORD") or getpass("Choose a local demo password (12–128 characters): ")
        if not 12 <= len(password) <= 128:
            raise SystemExit("Choose a password between 12 and 128 characters.")
        lecturer = User(
            email=DEV_EMAIL, display_name="Dr. Lina Hassan", role="lecturer", password_hash=passwords.hash(password),
        )
        db.add(lecturer)
        db.flush()
    if lecturer.role != "lecturer" or not lecturer.is_active:
        raise SystemExit("The demo email is already associated with a non-active lecturer account.")

    course = db.get(Course, DEMO_COURSE_ID)
    if course is not None and course.lecturer_id != lecturer.id:
        raise SystemExit("The demo course ID already belongs to another lecturer.")
    if course is None:
        conflict = db.scalar(select(Course).where(
            Course.lecturer_id == lecturer.id, Course.code == "NET302",
            Course.semester == "Semester 1", Course.academic_year == "2026/2027",
        ))
        if conflict is not None:
            raise SystemExit("The example NET302 offering already exists with another ID.")
        db.add(Course(
            id=DEMO_COURSE_ID, lecturer_id=lecturer.id, name="Network Design and Management",
            code="NET302", semester="Semester 1", academic_year="2026/2027",
            description="Design, address, and manage small IPv4 networks using practical scenarios.",
        ))
        db.flush()
        db.add_all(CourseTopic(course_id=DEMO_COURSE_ID, title=title, week=week, content=content)
                   for week, (title, content) in enumerate(TOPICS, 1))
        db.add_all(LearningObjective(course_id=DEMO_COURSE_ID, text=text) for text in OBJECTIVES)
    db.commit()


def main() -> None:
    engine = build_engine(Settings().database_url)
    try:
        with Session(engine) as db:
            seed(db)
    finally:
        engine.dispose()
    print(f"Fictional development lecturer available: {DEV_EMAIL}")


if __name__ == "__main__":
    main()
