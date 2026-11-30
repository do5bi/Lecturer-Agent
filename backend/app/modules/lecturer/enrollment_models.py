from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id, utc_now


class CourseEnrollment(Base):
    __tablename__ = "course_enrollments"
    __table_args__ = (
        UniqueConstraint("course_id", "student_id", name="uq_enrollments_course_student"),
        CheckConstraint(
            "(status = 'active' AND removed_at IS NULL) OR (status = 'removed' AND removed_at IS NOT NULL)",
            name="ck_enrollment_status",
        ),
        Index("ix_enrollments_course_status", "course_id", "status"),
        Index("ix_enrollments_student_id", "student_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"))
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(12), default="active")
    enrolled_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class EnrollmentEvent(Base):
    __tablename__ = "enrollment_events"
    __table_args__ = (
        CheckConstraint("action IN ('enrolled', 'removed', 'restored')", name="ck_enrollment_event_action"),
        Index("ix_enrollment_events_enrollment_id", "enrollment_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enrollment_id: Mapped[str] = mapped_column(ForeignKey("course_enrollments.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(12))
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


def new_enrollment(course_id: str, student_id: str) -> tuple[CourseEnrollment, EnrollmentEvent]:
    identity, now = new_id(), utc_now()
    return (
        CourseEnrollment(id=identity, course_id=course_id, student_id=student_id, enrolled_at=now, updated_at=now),
        EnrollmentEvent(enrollment_id=identity, action="enrolled", occurred_at=now),
    )
