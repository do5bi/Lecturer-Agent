"""Add lecturer missions and enforce course-scoped objective links."""

import sqlalchemy as sa
from alembic import op

revision = "0005_missions"
down_revision = "0004_enrollments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ux_learning_objectives_id_course", "learning_objectives", ["id", "course_id"], unique=True)
    op.create_table(
        "learning_missions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("topic_id", sa.String(36)),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime()),
        sa.Column("published_at", sa.DateTime()),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("archived_at", sa.DateTime()),
        sa.UniqueConstraint("id", "course_id", name="uq_learning_missions_id_course"),
        sa.ForeignKeyConstraint(["topic_id", "course_id"], ["course_topics.id", "course_topics.course_id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "(status IN ('draft', 'published') AND archived_at IS NULL) OR (status = 'archived' AND archived_at IS NOT NULL)",
            name="ck_learning_missions_status",
        ),
        sa.CheckConstraint(
            "status != 'published' OR (published_at IS NOT NULL AND due_at IS NOT NULL AND length(trim(instructions)) > 0)",
            name="ck_learning_missions_publication",
        ),
    )
    op.create_index("ix_learning_missions_course_status", "learning_missions", ["course_id", "status"])
    op.create_table(
        "mission_objectives",
        sa.Column("mission_id", sa.String(36), primary_key=True),
        sa.Column("objective_id", sa.String(36), primary_key=True),
        sa.Column("course_id", sa.String(36), nullable=False),
        sa.ForeignKeyConstraint(["mission_id", "course_id"], ["learning_missions.id", "learning_missions.course_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["objective_id", "course_id"], ["learning_objectives.id", "learning_objectives.course_id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_mission_objectives_objective_id", "mission_objectives", ["objective_id"])


def downgrade() -> None:
    op.drop_table("mission_objectives")
    op.drop_table("learning_missions")
    op.drop_index("ux_learning_objectives_id_course", table_name="learning_objectives")
