from datetime import datetime

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Index, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id, utc_now


class AgentConversation(Base):
    __tablename__ = "lecturer_agent_conversations"
    __table_args__ = (
        ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="RESTRICT"),
        Index("ix_lecturer_agent_course_updated", "lecturer_id", "course_id", "updated_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(String(36))
    lecturer_id: Mapped[str] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(120))
    revision: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now)


class AgentTurn(Base):
    __tablename__ = "lecturer_agent_turns"
    __table_args__ = (UniqueConstraint("conversation_id", "sequence", name="uq_lecturer_agent_turn_sequence"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("lecturer_agent_conversations.id", ondelete="CASCADE"))
    sequence: Mapped[int] = mapped_column()
    question: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class MaterialTextIndex(Base):
    __tablename__ = "lecturer_material_text_indexes"
    material_id: Mapped[str] = mapped_column(ForeignKey("learning_materials.id", ondelete="CASCADE"), primary_key=True)
    storage_key: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24))
    passages: Mapped[list] = mapped_column(JSON)
