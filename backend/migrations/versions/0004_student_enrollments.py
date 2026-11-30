"""Add course enrollments and retain an append-only enrollment history."""

import sqlalchemy as sa
from alembic import op

revision = "0004_enrollments"
down_revision = "0003_materials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "course_enrollments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("enrolled_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("removed_at", sa.DateTime()),
        sa.UniqueConstraint("course_id", "student_id", name="uq_enrollments_course_student"),
        sa.CheckConstraint(
            "(status = 'active' AND removed_at IS NULL) OR (status = 'removed' AND removed_at IS NOT NULL)",
            name="ck_enrollment_status",
        ),
    )
    op.create_index("ix_enrollments_course_status", "course_enrollments", ["course_id", "status"])
    op.create_index("ix_enrollments_student_id", "course_enrollments", ["student_id"])
    op.create_table(
        "enrollment_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enrollment_id", sa.String(36), sa.ForeignKey("course_enrollments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("action IN ('enrolled', 'removed', 'restored')", name="ck_enrollment_event_action"),
    )
    op.create_index("ix_enrollment_events_enrollment_id", "enrollment_events", ["enrollment_id"])


def downgrade() -> None:
    op.drop_table("enrollment_events")
    op.drop_table("course_enrollments")
