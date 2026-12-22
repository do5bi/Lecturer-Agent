from alembic import context

from app.core.config import Settings
from app.core.database import Base, build_engine


from app.modules.ai_agent import models as student_agent_models  # Registers student-agent models.
from app.core import identity  # Registers the shared identity models.
from app.modules.ai_agent import models as student_agent_models
from app.modules.lecturer import agent_models, course_models, enrollment_models, material_models, mission_models, policy_models, recommendation_models, workspace_models  # Registers the lecturer-owned models.
from app.modules.analytics import models as analytics_models  # Registers the Module 4 models.
from app.modules.student import models as student_models

target_metadata = Base.metadata


def migrate() -> None:
    engine = build_engine(Settings().database_url)
    try:
        if context.is_offline_mode():
            context.configure(
                url=engine.url,
                target_metadata=target_metadata,
                literal_binds=True,
            )
            with context.begin_transaction():
                context.run_migrations()
        else:
            with engine.connect() as connection:
                context.configure(connection=connection, target_metadata=target_metadata)
                with context.begin_transaction():
                    context.run_migrations()
    finally:
        engine.dispose()


migrate()
