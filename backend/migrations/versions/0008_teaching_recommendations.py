"""Persist lecturer recommendation lifecycle and optional validated analysis."""

import sqlalchemy as sa
from alembic import op


revision = "0008_teaching_recommendations"
down_revision = "0007_lecturer_agent"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lecturer_recommendations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("course_id", sa.String(36), nullable=False),
        sa.Column("lecturer_id", sa.String(36), nullable=False),
        sa.Column("rule_id", sa.String(48), nullable=False),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.Column("analysis", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="RESTRICT"),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'dismissed', 'resolved')", name="ck_recommendation_status"),
        sa.CheckConstraint("priority IN ('high', 'medium', 'low')", name="ck_recommendation_priority"),
    )
    op.create_index("ix_lecturer_recommendations_scope", "lecturer_recommendations", ["course_id", "lecturer_id"])


def downgrade() -> None:
    op.drop_table("lecturer_recommendations")
