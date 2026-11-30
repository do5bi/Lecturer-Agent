from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.lecturer.policy_schemas import Activity, Assistance


class AcademicPolicy(Base):
    __tablename__ = "course_academic_policies"
    __table_args__ = (
        CheckConstraint("activity IN (" + ", ".join(repr(item.value) for item in Activity) + ")",
                        name="ck_academic_policy_activity"),
        CheckConstraint("level IS NULL OR level IN (" + ", ".join(repr(item.value) for item in Assistance) + ")",
                        name="ck_academic_policy_level"),
        CheckConstraint("revision >= 1", name="ck_academic_policy_revision"),
    )

    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"), primary_key=True)
    activity: Mapped[str] = mapped_column(String(32), primary_key=True)
    level: Mapped[str | None] = mapped_column(String(24))
    explanation: Mapped[str] = mapped_column(Text, default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
