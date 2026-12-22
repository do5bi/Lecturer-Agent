from asyncio import run
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.database import build_engine
from app.integrations.lecturer_agent import LecturerAgentRequest, MockLecturerAgentProvider
from app.main import create_app


def test_health_connects_to_database(tmp_path):
    url = f"sqlite:///{(tmp_path / 'health.sqlite3').as_posix()}"
    with TestClient(create_app(Settings(database_url=url))) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "reachable"}


def test_health_reports_database_failure(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'health.sqlite3').as_posix()}"
    application = create_app(Settings(database_url=url))

    def fail_to_connect():
        raise OperationalError(None, None, RuntimeError("simulated DB failure"))

    with TestClient(application) as client:
        monkeypatch.setattr(application.state.engine, "connect", fail_to_connect)
        response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable"}


def test_swagger_and_openapi():
    with TestClient(create_app(Settings(database_url="sqlite:///:memory:"))) as client:
        docs = client.get("/docs")
        schema = client.get("/api/v1/openapi.json")

    assert docs.status_code == 200
    assert "Swagger UI" in docs.text
    assert "/api/v1/openapi.json" in docs.text
    assert schema.status_code == 200
    assert {"200", "503"} == set(schema.json()["paths"]["/api/v1/health"]["get"]["responses"])


def test_migration_and_foreign_key_enforcement(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migration.sqlite3').as_posix()}"
    monkeypatch.setenv("LECTURER_AGENT_DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")

    engine = build_engine(url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0014_observation_question_source"
    finally:
        engine.dispose()


def test_mock_reply_is_explicitly_labelled():
    reply = run(MockLecturerAgentProvider().respond(
        LecturerAgentRequest(course_id="demo-course", message="Summarize progress"),
    ))

    assert reply.provenance == "demo"
    assert reply.evidence_refs == ()
