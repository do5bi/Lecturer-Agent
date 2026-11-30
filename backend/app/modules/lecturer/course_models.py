from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id, utc_now


class RecordTimes:
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class Course(RecordTimes, Base):
    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("lecturer_id", "code", "semester", "academic_year", name="uq_courses_lecturer_offering"),
        CheckConstraint("semester IN ('Semester 1', 'Semester 2', 'Summer')", name="ck_courses_semester"),
        CheckConstraint(
            "(status = 'active' AND archived_at IS NULL) OR (status = 'archived' AND archived_at IS NOT NULL)",
            name="ck_courses_archive_status",
        ),
        Index("ix_courses_lecturer_status", "lecturer_id", "status"),
        Index("ux_courses_id_lecturer", "id", "lecturer_id", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    lecturer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(24))
    description: Mapped[str] = mapped_column(Text, default="")
    semester: Mapped[str] = mapped_column(String(20))
    academic_year: Mapped[str] = mapped_column(String(9))
    status: Mapped[str] = mapped_column(String(12), default="active")


class CourseTopic(RecordTimes, Base):
    __tablename__ = "course_topics"
    __table_args__ = (
        CheckConstraint("week BETWEEN 1 AND 53", name="ck_course_topics_week"),
        Index("ix_course_topics_course_week", "course_id", "week"),
        Index("ux_course_topics_id_course", "id", "course_id", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"))
    title: Mapped[str] = mapped_column(String(160))
    week: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text, default="")


class LearningObjective(RecordTimes, Base):
    __tablename__ = "learning_objectives"
    __table_args__ = (Index("ux_learning_objectives_id_course", "id", "course_id", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"), index=True)
    text: Mapped[str] = mapped_column(Text)
