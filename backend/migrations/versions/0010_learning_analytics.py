"""Module 4: concept graph, evidence cache, consent, and lecturer-approved interventions."""

import sqlalchemy as sa
from alembic import op


revision = "0010_learning_analytics"
down_revision = "0009_lecturer_workspace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analytics_concepts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("objective_id", sa.String(36), sa.ForeignKey("learning_objectives.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("course_id", "key", name="uq_analytics_concepts_course_key"),
    )
    op.create_index("ix_analytics_concepts_course_id", "analytics_concepts", ["course_id"])
    op.create_table(
        "analytics_prerequisites",
        sa.Column("prerequisite_id", sa.String(36), sa.ForeignKey("analytics_concepts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("concept_id", sa.String(36), sa.ForeignKey("analytics_concepts.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "analytics_evidence",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("concept_id", sa.String(36), sa.ForeignKey("analytics_concepts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("question_id", sa.String(64), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=False),
        sa.Column("misconception", sa.String(64), nullable=True),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("provenance", sa.String(12), nullable=False),
        sa.Column("external_id", sa.String(80), nullable=False),
        sa.CheckConstraint("source IN ('quiz', 'assignment', 'lab', 'chat', 'practice')", name="ck_analytics_evidence_source"),
        sa.CheckConstraint("provenance IN ('synthetic', 'module3')", name="ck_analytics_evidence_provenance"),
        sa.UniqueConstraint("provenance", "external_id", name="uq_analytics_evidence_external"),
    )
    op.create_index("ix_analytics_evidence_course_ts", "analytics_evidence", ["course_id", "ts"])
    op.create_table(
        "analytics_consent",
        sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("share_progress", sa.Boolean(), nullable=False),
        sa.Column("share_misconceptions", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "analytics_interventions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("concept_id", sa.String(36), sa.ForeignKey("analytics_concepts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("insight_id", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_analytics_interventions_course", "analytics_interventions", ["course_id", "created_at"])
    op.create_table(
        "analytics_intervention_targets",
        sa.Column("intervention_id", sa.String(36), sa.ForeignKey("analytics_interventions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("analytics_intervention_targets")
    op.drop_index("ix_analytics_interventions_course", table_name="analytics_interventions")
    op.drop_table("analytics_interventions")
    op.drop_table("analytics_consent")
    op.drop_index("ix_analytics_evidence_course_ts", table_name="analytics_evidence")
    op.drop_table("analytics_evidence")
    op.drop_table("analytics_prerequisites")
    op.drop_index("ix_analytics_concepts_course_id", table_name="analytics_concepts")
    op.drop_table("analytics_concepts")
