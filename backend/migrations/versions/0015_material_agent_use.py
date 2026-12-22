"""Let a lecturer approve a material for the student Personal Agent, separately from sharing it with students."""

import sqlalchemy as sa
from alembic import op

revision = "0015_material_agent_use"
down_revision = "0014_observation_question_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("learning_materials", sa.Column("agent_use", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("learning_materials") as batch:
        batch.drop_column("agent_use")
