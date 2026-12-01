from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LecturerPreferences(Base):
    __tablename__ = "lecturer_preferences"
    __table_args__ = (
        CheckConstraint("appearance IN ('system', 'light', 'dark')", name="ck_lecturer_preferences_appearance"),
    )

    lecturer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    appearance: Mapped[str] = mapped_column(String(8))
    recommendations: Mapped[bool] = mapped_column(Boolean)
    mission_deadlines: Mapped[bool] = mapped_column(Boolean)
    course_activity: Mapped[bool] = mapped_column(Boolean)
    sounds: Mapped[bool] = mapped_column(Boolean)


class LecturerNotification(Base):
    __tablename__ = "lecturer_notifications"
    __table_args__ = (
        ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="CASCADE"),
        CheckConstraint(
            "category IN ('recommendations', 'mission_deadlines', 'course_activity')",
            name="ck_lecturer_notifications_category",
        ),
        Index("ix_lecturer_notifications_inbox", "lecturer_id", "created_at", "id"),
        Index("ix_lecturer_notifications_unread", "lecturer_id", "read_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    lecturer_id: Mapped[str] = mapped_column(String(36))
    course_id: Mapped[str] = mapped_column(String(36))
    category: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(120))
    href: Mapped[str] = mapped_column(String(180))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
