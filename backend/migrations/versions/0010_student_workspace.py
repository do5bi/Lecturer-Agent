"""Student assignments, practice attempts and lecturer material visibility."""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision = "0010_student_workspace"
down_revision = "0009_lecturer_workspace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("learning_materials", sa.Column("student_visible", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table(
        "student_assignments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("enrollment_id", sa.String(36), sa.ForeignKey("course_enrollments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("mission_id", sa.String(36), sa.ForeignKey("learning_missions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("completed_at", sa.DateTime()),
        sa.Column("cancelled_at", sa.DateTime()),
        sa.Column("submission", sa.Text()),
        sa.UniqueConstraint("enrollment_id", "mission_id", "published_at", name="uq_student_assignment_publication"),
        sa.CheckConstraint("state IN ('assigned', 'in_progress', 'completed', 'cancelled')", name="ck_student_assignment_state"),
    )
    op.create_index("ix_student_assignments_mission", "student_assignments", ["mission_id"])
    op.create_index("ix_student_assignments_deadline", "student_assignments", ["enrollment_id", "state", "due_at"])
    op.create_table(
        "student_practice_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("enrollment_id", sa.String(36), sa.ForeignKey("course_enrollments.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("quiz_id", sa.String(36), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("feedback", sa.JSON(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_student_practice_enrollment", "student_practice_attempts", ["enrollment_id", "submitted_at"])
    backfill_assignments()


def backfill_assignments() -> None:
    db = op.get_bind()
    metadata = sa.MetaData()
    mission, enrollment, user, objective, link, assignment = (
        sa.Table(name, metadata, autoload_with=db) for name in (
            "learning_missions", "course_enrollments", "users", "learning_objectives",
            "mission_objectives", "student_assignments",
        )
    )
    for item in db.execute(sa.select(mission).where(mission.c.status == "published")).mappings().all():
        objectives = db.scalars(
            sa.select(objective.c.text).join(link, link.c.objective_id == objective.c.id)
            .where(link.c.mission_id == item["id"], objective.c.archived_at.is_(None))
            .order_by(objective.c.created_at, objective.c.id)
        ).all()
        recipients = db.scalars(
            sa.select(enrollment.c.id).join(user, user.c.id == enrollment.c.student_id)
            .where(enrollment.c.course_id == item["course_id"], enrollment.c.status == "active",
                   user.c.role == "student", user.c.is_active)
        ).all()
        snapshot = {key: item[key] for key in ("title", "description", "instructions", "topic_id")}
        snapshot["objectives"] = list(objectives)
        if recipients:
            db.execute(assignment.insert(), [
                dict(id=str(uuid4()), enrollment_id=key, mission_id=item["id"],
                     published_at=item["published_at"], due_at=item["due_at"], snapshot=snapshot, state="assigned")
                for key in recipients
            ])


def downgrade() -> None:
    op.drop_table("student_practice_attempts")
    op.drop_table("student_assignments")
    op.drop_column("learning_materials", "student_visible")
