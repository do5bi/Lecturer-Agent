from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Index, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.identity import new_id, utc_now


class LearningMaterial(Base):
    __tablename__ = "learning_materials"
    __table_args__ = (
        ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["topic_id", "course_id"], ["course_topics.id", "course_topics.course_id"], ondelete="RESTRICT"),
        CheckConstraint("size_bytes > 0", name="ck_learning_materials_size"),
        CheckConstraint("file_type IN ('pdf', 'ppt', 'pptx', 'doc', 'docx')", name="ck_learning_materials_type"),
        Index("ix_learning_materials_lecturer_course", "lecturer_id", "course_id"),
        Index("ix_learning_materials_topic", "topic_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    lecturer_id: Mapped[str] = mapped_column(String(36))
    course_id: Mapped[str] = mapped_column(String(36))
    topic_id: Mapped[str | None] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    original_filename: Mapped[str] = mapped_column(String(180))
    storage_key: Mapped[str] = mapped_column(String(32), unique=True)
    mime_type: Mapped[str] = mapped_column(String(110))
    file_type: Mapped[str] = mapped_column(String(4))
    size_bytes: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    version: Mapped[int] = mapped_column(Integer, default=1)
    student_visible: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Separate, explicit lecturer approval for the student Personal Agent to read and cite this file.
    agent_use: Mapped[bool] = mapped_column(default=False, server_default=false())

    __mapper_args__ = {"version_id_col": version}


class RetiredMaterialFile(Base):
    __tablename__ = "retired_material_files"

    storage_key: Mapped[str] = mapped_column(String(32), primary_key=True)
