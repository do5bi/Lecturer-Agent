"""Seed a disposable, fictional Module 3 demonstration database."""

from datetime import UTC, datetime, timedelta
from os import environ
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import passwords
from app.core.config import Settings
from app.core.database import build_engine
from app.core.identity import User
from app.modules.ai_agent.contracts import DEMO_COURSE_ID, DEMO_STUDENT_EMAIL
from app.modules.ai_agent.learning import VerifiedAttempt, record_verified_attempt
from app.modules.ai_agent.service import provision_agent
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.enrollment_models import new_enrollment


def main():
    settings = Settings()
    if not settings.student_agent_demo or not settings.database_url.startswith("sqlite:///"):
        raise SystemExit("Enable demo mode and use a dedicated SQLite database.")
    password = environ["STUDENT_AGENT_DEMO_PASSWORD"]
    if not 12 <= len(password) <= 128:
        raise SystemExit("Choose a demo password between 12 and 128 characters.")
    engine = build_engine(settings.database_url)
    try:
        with Session(engine) as db:
            if db.scalar(select(User.id).limit(1)):
                raise SystemExit("Use a fresh database without existing users.")
            lecturer = User(email="student-agent-lecturer@example.test", display_name="Demo Lecturer",
                            role="lecturer", password_hash=passwords.hash(password))
            student = User(email=DEMO_STUDENT_EMAIL, display_name="Demo Student", role="student",
                           password_hash=passwords.hash(password))
            db.add_all([lecturer, student])
            db.flush()
            course = Course(id=DEMO_COURSE_ID, lecturer_id=lecturer.id, name="Routing Fundamentals", code="NET302",
                            semester="Semester 1", academic_year="2026/2027",
                            description="Routing uses destination prefixes to select where to forward packets.")
            db.add(course)
            db.flush()
            enrollment, event = new_enrollment(course.id, student.id)
            objective = LearningObjective(course_id=course.id, text="Explain how routing uses destination prefixes.")
            db.add_all([enrollment, objective, CourseTopic(course_id=course.id, week=1, title="Routing",
                       content="Routers compare destination prefixes and select the longest matching prefix.")])
            db.flush()
            db.add(event)
            db.commit()
            provision_agent(db, student.id, course.id)
            for index in range(2):
                record_verified_attempt(db, student.id, course.id, "student_learning", VerifiedAttempt(
                    attempt_id=UUID(int=index + 1), objective_id=objective.id, outcome="incorrect",
                    misconception_code="prefix_confusion", observed_at=datetime.now(UTC) - timedelta(days=2 - index),
                    provenance="demo",
                ))
            db.commit()
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
