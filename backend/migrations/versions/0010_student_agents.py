"""Add a student agent identity for each provisioned enrollment."""

from alembic import op
import sqlalchemy as sa


revision = "0010_student_agents"
down_revision = "0009_lecturer_workspace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "student_agents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("enrollment_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["enrollment_id"], ["course_enrollments.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("enrollment_id", name="uq_student_agents_enrollment"),
    )


def downgrade() -> None:
    op.drop_table("student_agents")
