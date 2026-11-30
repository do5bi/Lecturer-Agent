"""Store lecturer learning material metadata and pending file removals."""

import sqlalchemy as sa
from alembic import op

revision = "0003_materials"
down_revision = "0002_courses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ux_courses_id_lecturer", "courses", ["id", "lecturer_id"], unique=True)
    op.create_index("ux_course_topics_id_course", "course_topics", ["id", "course_id"], unique=True)
    op.create_table(
        "learning_materials",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lecturer_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(36), nullable=False),
        sa.Column("topic_id", sa.String(36)),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.String(180), nullable=False),
        sa.Column("storage_key", sa.String(32), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(110), nullable=False),
        sa.Column("file_type", sa.String(4), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["topic_id", "course_id"], ["course_topics.id", "course_topics.course_id"], ondelete="RESTRICT"),
        sa.CheckConstraint("size_bytes > 0", name="ck_learning_materials_size"),
        sa.CheckConstraint("file_type IN ('pdf', 'ppt', 'pptx', 'doc', 'docx')", name="ck_learning_materials_type"),
    )
    op.create_index("ix_learning_materials_lecturer_course", "learning_materials", ["lecturer_id", "course_id"])
    op.create_index("ix_learning_materials_topic", "learning_materials", ["topic_id"])
    op.create_table("retired_material_files", sa.Column("storage_key", sa.String(32), primary_key=True))


def downgrade() -> None:
    op.drop_table("retired_material_files")
    op.drop_table("learning_materials")
    op.drop_index("ux_course_topics_id_course", table_name="course_topics")
    op.drop_index("ux_courses_id_lecturer", table_name="courses")
