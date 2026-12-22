"""Module 3: an unavailable local Ollama is reported clearly to the student. Fictional data only."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.lecturer.course_models import CourseTopic
from app.seed_development import DEMO_COURSE_ID, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)

AGENT = f"/api/v1/student/courses/{DEMO_COURSE_ID}/agent"


def test_offline_ollama_returns_a_clear_message(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email == "maya.chen@example.test").values(password_hash=test_hash))
        db.commit()
        topic = db.scalar(select(CourseTopic.id).where(CourseTopic.course_id == DEMO_COURSE_ID))
    # Real provider wiring, pointed at a closed loopback port so no Ollama answers.
    offline = settings.model_copy(update={"ai_provider": "ollama", "ollama_base_url": "http://127.0.0.1:9",
                                          "ollama_connect_timeout_seconds": 0.5})
    with TestClient(create_app(offline)) as client:
        headers = login(client, "maya.chen@example.test")
        assert client.put(AGENT, headers=headers).status_code == 200
        conversation = client.post(AGENT + "/conversations", headers=headers, json={"title": "Masks", "context_id": topic})
        assert conversation.status_code == 201, conversation.text
        url = f"{AGENT}/conversations/{conversation.json()['id']}/messages"
        plain = client.post(url, headers=headers, json={"request_id": str(uuid4()), "message": "How does routing work?"})
        subnet = client.post(url, headers=headers, json={"request_id": str(uuid4()),
                                                         "message": "I think a /27 mask is 255.255.255.27. Is that right?"})
    assert plain.status_code == 503
    assert plain.json()["detail"] == "Ollama is offline. Start Ollama on this computer and try again."
    # Computed facts and a check question need no model, so the student still gets a correct answer.
    assert subnet.status_code == 200, subnet.text
    answer = subnet.json()["reply"]["answer"]
    assert answer.startswith("The tutor model is unavailable right now. Ollama is offline.")
    assert "A /27 mask is 255.255.255.224, not 255.255.255.27." in answer
    assert subnet.json()["reply"]["provenance"] == "deterministic"
    # The fallback reply states the /27 mask, so the check asks about another mask.
    assert subnet.json()["check"]["question_id"].endswith(":mask-to-prefix")
