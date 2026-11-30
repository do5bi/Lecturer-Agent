from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id
from app.modules.lecturer.course_models import RecordTimes


class LearningMission(RecordTimes, Base):
    __tablename__ = "learning_missions"
    __table_args__ = (
        UniqueConstraint("id", "course_id", name="uq_learning_missions_id_course"),
        ForeignKeyConstraint(["topic_id", "course_id"], ["course_topics.id", "course_topics.course_id"], ondelete="RESTRICT"),
        CheckConstraint(
            "(status IN ('draft', 'published') AND archived_at IS NULL) OR (status = 'archived' AND archived_at IS NOT NULL)",
            name="ck_learning_missions_status",
        ),
        CheckConstraint(
            "status != 'published' OR (published_at IS NOT NULL AND due_at IS NOT NULL AND length(trim(instructions)) > 0)",
            name="ck_learning_missions_publication",
        ),
        Index("ix_learning_missions_course_status", "course_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"))
    topic_id: Mapped[str | None] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(12), default="draft")


class MissionObjective(Base):
    __tablename__ = "mission_objectives"
    __table_args__ = (
        ForeignKeyConstraint(["mission_id", "course_id"], ["learning_missions.id", "learning_missions.course_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["objective_id", "course_id"], ["learning_objectives.id", "learning_objectives.course_id"], ondelete="RESTRICT"),
        Index("ix_mission_objectives_objective_id", "objective_id"),
    )

    mission_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    objective_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    course_id: Mapped[str] = mapped_column(String(36))
