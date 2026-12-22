"""Module 2 material grants with the real app wiring: the agent cites only shared, agent-approved materials.

Fictional NET302 accounts and an original fictional lesson only.
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.lecturer.course_models import CourseTopic
from app.modules.lecturer.material_validation import MIME_TYPES
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)
from test_lecturer_agent import docx

MAYA = "maya.chen@example.test"
AGENT = f"/api/v1/student/courses/{DEMO_COURSE_ID}/agent"
LESSON = "Quokka rule: a /27 prefix gives the subnet mask 255.255.255.224 and blocks of 32 addresses."


@pytest.fixture
def net302(store, monkeypatch, test_hash, tmp_path):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email == MAYA).values(password_hash=test_hash))
        db.commit()
        topic = db.scalar(select(CourseTopic.id).where(CourseTopic.course_id == DEMO_COURSE_ID))
    app = create_app(settings.model_copy(update={"ai_provider": "mock", "material_storage_dir": tmp_path / "files"}))
    with TestClient(app) as lecturer, TestClient(app) as student:
        lecturer_headers = login(lecturer, DEV_EMAIL)
        student_headers = login(student, MAYA)
        assert student.put(AGENT, headers=student_headers).status_code == 200
        material = lecturer.post("/api/v1/materials", headers=lecturer_headers, data={
            "title": "Quokka subnet lesson", "course_id": DEMO_COURSE_ID, "topic_id": topic, "student_visible": "true",
        }, files={"file": ("lesson.docx", docx(LESSON), MIME_TYPES["docx"])})
        assert material.status_code == 201, material.text

        def set_agent_use(value):
            fields = {"title": (None, "Quokka subnet lesson"), "course_id": (None, DEMO_COURSE_ID),
                      "topic_id": (None, topic), "student_visible": (None, "true"), "agent_use": (None, value)}
            response = lecturer.put(f"/api/v1/materials/{material.json()['id']}", headers=lecturer_headers, files=fields)
            assert response.status_code == 200, response.text

        def ask():
            conversation = student.post(AGENT + "/conversations", headers=student_headers, json={"context_id": topic})
            url = f"{AGENT}/conversations/{conversation.json()['id']}"
            turn = student.post(url + "/messages", headers=student_headers,
                                json={"request_id": str(uuid4()), "message": "What is the quokka rule?"})
            assert turn.status_code == 200, turn.text
            return url, turn.json()
        yield student, student_headers, material.json()["id"], set_agent_use, ask


def test_a_shared_material_is_not_used_by_the_agent_without_approval(net302):
    student, headers, material_id, _, ask = net302
    assert student.get(f"/api/v1/student/courses/{DEMO_COURSE_ID}", headers=headers).text.count(material_id) >= 1
    _, turn = ask()
    assert not any(item.startswith("material:") for item in turn["reply"]["citation_ids"])
    assert "Quokka" not in turn["reply"]["answer"]


def test_an_approved_material_is_cited_and_a_revoked_approval_hides_it(net302):
    student, headers, material_id, set_agent_use, ask = net302
    set_agent_use("true")
    url, turn = ask()
    cited = [item for item in turn["reply"]["citation_ids"] if item.startswith(f"material:{material_id}:")]
    assert cited and "Quokka rule" in turn["reply"]["answer"]
    citation = f"{url}/turns/{turn['id']}/citations/{cited[0]}"
    opened = student.get(citation, headers=headers)
    assert opened.status_code == 200 and "255.255.255.224" in opened.text

    set_agent_use("false")
    assert student.get(citation, headers=headers).status_code == 404
