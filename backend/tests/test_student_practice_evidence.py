"""Module 2: scored practice answers become Module 3 verified attempts. Fictional data only."""

from uuid import UUID, uuid4, uuid5

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.learning import MISCONCEPTION_CODES
from app.modules.ai_agent.models import Observation
from app.modules.student.practice import ITEMS, QUIZ_ID
from app.seed_development import DEMO_COURSE_ID, OBJECTIVES, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)

MAYA, IDRIS = "maya.chen@example.test", "idris.rahman@example.test"
COURSE = f"/api/v1/student/courses/{DEMO_COURSE_ID}"


def test_every_question_maps_to_an_objective_and_every_wrong_option_to_a_known_code():
    for item in ITEMS:
        assert item.objective in OBJECTIVES
        wrong = set(range(len(item.question.options))) - {item.correct}
        assert set(item.misconceptions) == wrong
        assert set(item.misconceptions.values()) <= MISCONCEPTION_CODES


def submit(client, headers, answers, attempt_id=None):
    attempt_id = attempt_id or str(uuid4())
    response = client.post(f"{COURSE}/practice/{QUIZ_ID}/attempts", headers=headers,
                           json={"attempt_id": attempt_id, "answers": answers})
    assert response.status_code == 200, response.text
    return attempt_id


def test_wrong_options_reach_module3_with_question_ids_and_codes(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email.in_([MAYA, IDRIS])).values(password_hash=test_hash))
        db.commit()
    wrong_network_and_hosts = {"network": 2, "broadcast": 3, "hosts": 0}
    with TestClient(create_app(settings)) as client:
        # Without an enabled agent the quiz still works and nothing is sent.
        headers = login(client, IDRIS)
        submit(client, headers, wrong_network_and_hosts)
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Observation)) == 0

        headers = login(client, MAYA)
        assert client.put(COURSE + "/agent", headers=headers).status_code == 200
        attempt_id = submit(client, headers, wrong_network_and_hosts)
        submit(client, headers, wrong_network_and_hosts, attempt_id)  # Idempotent retry.
    with Session(engine) as db:
        rows = {row.question_id: row for row in db.scalars(select(Observation))}
    assert set(rows) == {f"{QUIZ_ID}:network", f"{QUIZ_ID}:broadcast", f"{QUIZ_ID}:hosts"}
    network = rows[f"{QUIZ_ID}:network"]
    assert (network.outcome, network.misconception_code) == ("incorrect", "host_address_as_network")
    assert network.attempt_id == str(uuid5(UUID(attempt_id), "network"))
    assert network.activity_source == "practice" and network.source == "student_learning"
    assert (rows[f"{QUIZ_ID}:broadcast"].outcome, rows[f"{QUIZ_ID}:broadcast"].misconception_code) == ("correct", None)
    assert rows[f"{QUIZ_ID}:hosts"].misconception_code == "wrong_block_size"
