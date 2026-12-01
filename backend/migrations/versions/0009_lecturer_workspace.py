"""Persist lecturer notifications and workspace preferences."""

import sqlalchemy as sa
from alembic import op


revision = "0009_lecturer_workspace"
down_revision = "0008_teaching_recommendations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lecturer_preferences",
        sa.Column("lecturer_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("appearance", sa.String(8), nullable=False),
        sa.Column("recommendations", sa.Boolean(), nullable=False),
        sa.Column("mission_deadlines", sa.Boolean(), nullable=False),
        sa.Column("course_activity", sa.Boolean(), nullable=False),
        sa.Column("sounds", sa.Boolean(), nullable=False),
        sa.CheckConstraint("appearance IN ('system', 'light', 'dark')", name="ck_lecturer_preferences_appearance"),
    )
    op.create_table(
        "lecturer_notifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("lecturer_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(36), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("href", sa.String(180), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime()),
        sa.ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "category IN ('recommendations', 'mission_deadlines', 'course_activity')",
            name="ck_lecturer_notifications_category",
        ),
    )
    op.create_index("ix_lecturer_notifications_inbox", "lecturer_notifications", ["lecturer_id", "created_at", "id"])
    op.create_index("ix_lecturer_notifications_unread", "lecturer_notifications", ["lecturer_id", "read_at"])


def downgrade() -> None:
    op.drop_table("lecturer_notifications")
    op.drop_table("lecturer_preferences")
