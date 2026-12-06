"""Tables owned by Module 4. Other modules' tables are only read, never changed."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id, utc_now


class AnalyticsConcept(Base):
    """A node in a course's concept graph. `objective_id` maps Module 3 observations onto it."""

    __tablename__ = "analytics_concepts"
    __table_args__ = (UniqueConstraint("course_id", "key", name="uq_analytics_concepts_course_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)
    objective_id: Mapped[str | None] = mapped_column(ForeignKey("learning_objectives.id", ondelete="SET NULL"), default=None)


class AnalyticsPrerequisite(Base):
    __tablename__ = "analytics_prerequisites"

    prerequisite_id: Mapped[str] = mapped_column(ForeignKey("analytics_concepts.id", ondelete="CASCADE"), primary_key=True)
    concept_id: Mapped[str] = mapped_column(ForeignKey("analytics_concepts.id", ondelete="CASCADE"), primary_key=True)


class AnalyticsEvidence(Base):
    """Module 4's evidence cache, filled by the Module 3 adapter or the labelled synthetic seed."""

    __tablename__ = "analytics_evidence"
    __table_args__ = (
        CheckConstraint("source IN ('quiz', 'assignment', 'lab', 'chat', 'practice')", name="ck_analytics_evidence_source"),
        CheckConstraint("provenance IN ('synthetic', 'module3')", name="ck_analytics_evidence_provenance"),
        UniqueConstraint("provenance", "external_id", name="uq_analytics_evidence_external"),
        Index("ix_analytics_evidence_course_ts", "course_id", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    concept_id: Mapped[str] = mapped_column(ForeignKey("analytics_concepts.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(16))
    question_id: Mapped[str] = mapped_column(String(64))
    correct: Mapped[bool] = mapped_column(Boolean)
    misconception: Mapped[str | None] = mapped_column(String(64), default=None)
    ts: Mapped[datetime] = mapped_column(DateTime)
    provenance: Mapped[str] = mapped_column(String(12))
    external_id: Mapped[str] = mapped_column(String(80))


class AnalyticsConsent(Base):
    __tablename__ = "analytics_consent"

    student_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    share_progress: Mapped[bool] = mapped_column(Boolean, default=False)
    share_misconceptions: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Intervention(Base):
    __tablename__ = "analytics_interventions"
    __table_args__ = (Index("ix_analytics_interventions_course", "course_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    concept_id: Mapped[str] = mapped_column(ForeignKey("analytics_concepts.id", ondelete="CASCADE"))
    insight_id: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # When the intervention takes effect. In snapshot replay this is the replayed date.
    created_at: Mapped[datetime] = mapped_column(DateTime)
    # Wall-clock time of the lecturer's approval, kept for the audit trail.
    approved_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class InterventionTarget(Base):
    __tablename__ = "analytics_intervention_targets"

    intervention_id: Mapped[str] = mapped_column(ForeignKey("analytics_interventions.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
