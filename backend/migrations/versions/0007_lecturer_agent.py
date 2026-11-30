"""Add lecturer conversations, turns and private document text indexes."""

import sqlalchemy as sa
from alembic import op


revision = "0007_lecturer_agent"
down_revision = "0006_academic_policies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lecturer_agent_conversations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("course_id", sa.String(36), nullable=False),
        sa.Column("lecturer_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["course_id", "lecturer_id"], ["courses.id", "courses.lecturer_id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_lecturer_agent_course_updated", "lecturer_agent_conversations",
                    ["lecturer_id", "course_id", "updated_at"])
    op.create_table(
        "lecturer_agent_turns",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("lecturer_agent_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_lecturer_agent_turn_sequence"),
    )
    op.create_table(
        "lecturer_material_text_indexes",
        sa.Column("material_id", sa.String(36), sa.ForeignKey("learning_materials.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("storage_key", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("passages", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("lecturer_material_text_indexes")
    op.drop_table("lecturer_agent_turns")
    op.drop_table("lecturer_agent_conversations")
