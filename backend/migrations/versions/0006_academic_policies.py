"""Add course-scoped academic policies."""

import sqlalchemy as sa
from alembic import op


revision = "0006_academic_policies"
down_revision = "0005_missions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "course_academic_policies",
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("activity", sa.String(32), primary_key=True),
        sa.Column("level", sa.String(24)),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "activity IN ('lecture_revision', 'individual_assignments', 'group_projects', 'practice_quizzes', "
            "'official_quizzes', 'midterm_examinations', 'final_examinations', 'post_assessment_review')",
            name="ck_academic_policy_activity",
        ),
        sa.CheckConstraint("level IS NULL OR level IN ('full_assistance', 'guided_hints', 'conceptual_guidance', 'disabled')",
                           name="ck_academic_policy_level"),
        sa.CheckConstraint("revision >= 1", name="ck_academic_policy_revision"),
    )


def downgrade() -> None:
    op.drop_table("course_academic_policies")
