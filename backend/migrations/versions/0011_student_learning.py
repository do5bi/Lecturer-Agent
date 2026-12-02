"""Store private conversations, learning observations, preferences, and practice plans."""

from alembic import op
import sqlalchemy as sa


revision = '0011_student_learning'
down_revision = '0010_student_agents'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('student_agent_conversations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('agent_id', sa.String(length=36), nullable=False),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('context_id', sa.String(length=36), nullable=True),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['agent_id'], ['student_agents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_student_conversations_agent_id', 'student_agent_conversations', ['agent_id', 'id'], unique=False)
    op.create_table('student_agent_plans',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('agent_id', sa.String(length=36), nullable=False),
        sa.Column('context_id', sa.String(length=36), nullable=True),
        sa.Column('context_revision', sa.String(length=120), nullable=False),
        sa.Column('policy_revision', sa.Integer(), nullable=False),
        sa.Column('items', sa.JSON(), nullable=False),
        sa.Column('stale', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['agent_id'], ['student_agents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_student_plans_agent_id', 'student_agent_plans', ['agent_id', 'id'], unique=False)
    op.create_table('student_agent_observations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('agent_id', sa.String(length=36), nullable=False),
        sa.Column('objective_id', sa.String(length=36), nullable=False),
        sa.Column('source', sa.String(length=32), nullable=False),
        sa.Column('attempt_id', sa.String(length=36), nullable=False),
        sa.Column('outcome', sa.String(length=12), nullable=False),
        sa.Column('misconception_code', sa.String(length=64), nullable=True),
        sa.Column('observed_at', sa.DateTime(), nullable=False),
        sa.Column('provenance', sa.String(length=12), nullable=False),
        sa.Column('practice_plan_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['practice_plan_id'], ['student_agent_plans.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['agent_id'], ['student_agents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['objective_id'], ['learning_objectives.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('agent_id', 'source', 'attempt_id', 'objective_id')
    )
    op.create_index('ix_student_observation_agent_id', 'student_agent_observations', ['agent_id', 'id'], unique=False)
    op.create_table('student_agent_preferences',
        sa.Column('agent_id', sa.String(length=36), nullable=False),
        sa.Column('study_style', sa.String(length=24), nullable=True),
        sa.Column('collect_memory', sa.Boolean(), nullable=False),
        sa.Column('share_lecturer', sa.Boolean(), nullable=False),
        sa.Column('share_analytics', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['agent_id'], ['student_agents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('agent_id')
    )
    op.create_table('student_agent_turns',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('conversation_id', sa.String(length=36), nullable=False),
        sa.Column('request_id', sa.String(length=36), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('reply', sa.JSON(), nullable=False),
        sa.Column('activity', sa.String(length=40), nullable=False),
        sa.Column('context_revision', sa.String(length=120), nullable=False),
        sa.Column('policy_revision', sa.Integer(), nullable=False),
        sa.Column('source_refs', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['conversation_id'], ['student_agent_conversations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('conversation_id', 'request_id')
    )


def downgrade() -> None:
    op.drop_table('student_agent_turns')
    op.drop_table('student_agent_preferences')
    op.drop_index('ix_student_observation_agent_id', table_name='student_agent_observations')
    op.drop_table('student_agent_observations')
    op.drop_index('ix_student_plans_agent_id', table_name='student_agent_plans')
    op.drop_table('student_agent_plans')
    op.drop_index('ix_student_conversations_agent_id', table_name='student_agent_conversations')
    op.drop_table('student_agent_conversations')
