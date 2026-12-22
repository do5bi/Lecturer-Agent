"""Store an optional stable question ID and activity type with each learning observation."""

import sqlalchemy as sa
from alembic import op

revision = "0014_observation_question_source"
down_revision = "0013_module2_module4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("student_agent_observations", sa.Column("question_id", sa.String(length=64), nullable=True))
    op.add_column("student_agent_observations", sa.Column("activity_source", sa.String(length=16), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("student_agent_observations") as batch:
        batch.drop_column("activity_source")
        batch.drop_column("question_id")
