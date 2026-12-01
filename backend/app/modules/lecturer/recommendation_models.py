from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TeachingRecommendation(Base):
    __tablename__ = "lecturer_recommendations"
    __table_args__ = (
        ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('pending', 'accepted', 'dismissed', 'resolved')", name="ck_recommendation_status"),
        CheckConstraint("priority IN ('high', 'medium', 'low')", name="ck_recommendation_priority"),
        Index("ix_lecturer_recommendations_scope", "course_id", "lecturer_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    course_id: Mapped[str] = mapped_column(String(36))
    lecturer_id: Mapped[str] = mapped_column(String(36))
    rule_id: Mapped[str] = mapped_column(String(48))
    priority: Mapped[str] = mapped_column(String(8))
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12))
    revision: Mapped[int]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    resolved_at: Mapped[datetime | None]
    history: Mapped[list] = mapped_column(JSON)
    analysis: Mapped[dict | None] = mapped_column(JSON)
