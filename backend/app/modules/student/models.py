from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id, utc_now


class Assignment(Base):
    __tablename__ = "student_assignments"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "mission_id", "published_at", name="uq_student_assignment_publication"),
        CheckConstraint("state IN ('assigned', 'in_progress', 'completed', 'cancelled')", name="ck_student_assignment_state"),
        Index("ix_student_assignments_mission", "mission_id"),
        Index("ix_student_assignments_deadline", "enrollment_id", "state", "due_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    enrollment_id: Mapped[str] = mapped_column(ForeignKey("course_enrollments.id", ondelete="RESTRICT"))
    mission_id: Mapped[str] = mapped_column(ForeignKey("learning_missions.id", ondelete="RESTRICT"))
    published_at: Mapped[datetime] = mapped_column(DateTime)
    due_at: Mapped[datetime] = mapped_column(DateTime)
    snapshot: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(12), default="assigned")
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    submission: Mapped[str | None] = mapped_column(Text)


class PracticeAttempt(Base):
    __tablename__ = "student_practice_attempts"
    __table_args__ = (Index("ix_student_practice_enrollment", "enrollment_id", "submitted_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    enrollment_id: Mapped[str] = mapped_column(ForeignKey("course_enrollments.id", ondelete="RESTRICT"), primary_key=True)
    quiz_id: Mapped[str] = mapped_column(String(36))
    answers: Mapped[dict] = mapped_column(JSON)
    feedback: Mapped[list] = mapped_column(JSON)
    score: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
