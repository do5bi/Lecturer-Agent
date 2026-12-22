from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id, utc_now


class StudentAgent(Base):
    __tablename__ = "student_agents"
    __table_args__ = (UniqueConstraint("enrollment_id", name="uq_student_agents_enrollment"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    enrollment_id: Mapped[str] = mapped_column(ForeignKey("course_enrollments.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Conversation(Base):
    __tablename__ = "student_agent_conversations"
    __table_args__ = (Index("ix_student_conversations_agent_id", "agent_id", "id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(ForeignKey("student_agents.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120))
    context_id: Mapped[str | None] = mapped_column(String(36))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Turn(Base):
    __tablename__ = "student_agent_turns"
    __table_args__ = (UniqueConstraint("conversation_id", "request_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("student_agent_conversations.id", ondelete="CASCADE"))
    request_id: Mapped[str] = mapped_column(String(36))
    question: Mapped[str] = mapped_column(Text)
    reply: Mapped[dict] = mapped_column(JSON)
    activity: Mapped[str] = mapped_column(String(40))
    context_revision: Mapped[str] = mapped_column(String(120))
    policy_revision: Mapped[int] = mapped_column(Integer)
    source_refs: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Preferences(Base):
    __tablename__ = "student_agent_preferences"

    agent_id: Mapped[str] = mapped_column(ForeignKey("student_agents.id", ondelete="CASCADE"), primary_key=True)
    study_style: Mapped[str | None] = mapped_column(String(24))
    collect_memory: Mapped[bool] = mapped_column(Boolean, default=True)
    share_lecturer: Mapped[bool] = mapped_column(Boolean, default=False)
    share_analytics: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Observation(Base):
    __tablename__ = "student_agent_observations"
    __table_args__ = (UniqueConstraint("agent_id", "source", "attempt_id", "objective_id"),
                      Index("ix_student_observation_agent_id", "agent_id", "id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("student_agents.id", ondelete="CASCADE"))
    objective_id: Mapped[str] = mapped_column(ForeignKey("learning_objectives.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(32))
    attempt_id: Mapped[str] = mapped_column(String(36))
    outcome: Mapped[str] = mapped_column(String(12))
    misconception_code: Mapped[str | None] = mapped_column(String(64))
    observed_at: Mapped[datetime] = mapped_column(DateTime)
    provenance: Mapped[str] = mapped_column(String(12))
    practice_plan_id: Mapped[int | None] = mapped_column(ForeignKey("student_agent_plans.id", ondelete="SET NULL"))
    # Optional producer details. `source` above is the intake channel; this is the activity type.
    question_id: Mapped[str | None] = mapped_column(String(64))
    activity_source: Mapped[str | None] = mapped_column(String(16))


class LearningPlan(Base):
    __tablename__ = "student_agent_plans"
    __table_args__ = (Index("ix_student_plans_agent_id", "agent_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("student_agents.id", ondelete="CASCADE"))
    context_id: Mapped[str | None] = mapped_column(String(36))
    context_revision: Mapped[str] = mapped_column(String(120))
    policy_revision: Mapped[int] = mapped_column(Integer)
    items: Mapped[list] = mapped_column(JSON)
    stale: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
