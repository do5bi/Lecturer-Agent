"""Part B: a suspected misconception in chat leads to a check question; only the graded answer is evidence.

Fictional students and synthetic data only.
"""
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.contracts import CheckQuestion, StudentAgentContracts
from app.modules.ai_agent.conversations import check_question, suspected_code
from app.modules.ai_agent.models import Observation
from app.modules.analytics.seed import ensure_graph
from app.modules.ai_agent.subnet_facts import mentioned_values
from app.modules.lecturer.course_models import CourseTopic
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.policy_schemas import Activity
from app.modules.student.check_questions import pick_check_question
from app.modules.student.practice import CHECK_BANK_ID, QUIZ_3_ID
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)

MAYA, IDRIS = "maya.chen@example.test", "idris.rahman@example.test"
COURSE = f"/api/v1/student/courses/{DEMO_COURSE_ID}"
AGENT = COURSE + "/agent"
WRONG_MASK = "I think a /27 mask is 255.255.255.27. Is that right?"
SHARE = {"study_style": None, "collect_memory": True, "share_lecturer": False, "share_analytics": True}


@pytest.fixture
def app_client(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        ensure_graph(db, DEMO_COURSE_ID)  # Concept graph only, no synthetic evidence.
        db.execute(update(User).where(User.email.in_([MAYA, IDRIS])).values(password_hash=test_hash))
        db.commit()
        topic = db.scalar(select(CourseTopic.id).where(CourseTopic.course_id == DEMO_COURSE_ID))
    # The labelled demo provider: no model, so this also covers the mock path.
    with TestClient(create_app(settings.model_copy(update={"ai_provider": "mock"}))) as client:
        yield client, engine, topic


def start_chat(client, email, topic, preferences=SHARE):
    headers = login(client, email)
    assert client.put(AGENT, headers=headers).status_code == 200
    assert client.put(AGENT + "/preferences", headers=headers, json=preferences).status_code == 200
    conversation = client.post(AGENT + "/conversations", headers=headers, json={"title": "Masks", "context_id": topic})
    assert conversation.status_code == 201, conversation.text
    url = f"{AGENT}/conversations/{conversation.json()['id']}"

    def send(message):
        response = client.post(url + "/messages", headers=headers, json={"request_id": str(uuid4()), "message": message})
        assert response.status_code == 200, response.text
        return response.json()
    return headers, url, send


def answer(client, headers, question_id, selected):
    response = client.post(COURSE + "/practice/checks", headers=headers,
                           json={"attempt_id": str(uuid4()), "question_id": question_id, "selected": selected})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_confident_suspicion_offers_a_check_question_without_its_answer_key(app_client):
    client, _, topic = app_client
    headers, url, send = start_chat(client, MAYA, topic)
    turn = send(WRONG_MASK)
    check = turn["check"]
    # The reply already gives the /27 mask, so the check asks about a different mask.
    assert "255.255.255.224" in turn["reply"]["answer"]
    assert check == {"question_id": f"{QUIZ_3_ID}:mask-to-prefix",
                     "prompt": "Which prefix length matches the mask 255.255.248.0?",
                     "options": ["/21", "/22", "/20", "/24"]}
    # The suspicion is not stored: reopening the conversation shows no check question.
    assert all(item["check"] is None for item in client.get(url, headers=headers).json()["items"])
    # A chat message alone is never evidence.
    with Session(app_client[1]) as db:
        assert db.scalars(select(Observation)).all() == []


@pytest.mark.parametrize("message", ["A /27 mask is 255.255.255.224.", "How does routing work?", "Thanks!",
                                     "Can you explain subnetting?"])
def test_correct_statements_and_questions_get_no_check_question(app_client, message):
    client, _, topic = app_client
    _, _, send = start_chat(client, MAYA, topic)
    assert send(message)["check"] is None


def test_a_wrong_check_answer_is_recorded_from_the_answer_key_and_reaches_learning_analytics(app_client):
    client, engine, topic = app_client
    for email in (MAYA, IDRIS):
        headers, _, send = start_chat(client, email, topic)
        check = send(WRONG_MASK)["check"]
        result = answer(client, headers, check["question_id"], 1)
        assert result == {"question_id": check["question_id"], "selected": 1, "correct": 0, "is_correct": False,
                          "explanation": result["explanation"], "recorded": True, "provenance": "demo"}
        # The same code next time offers a question the student has not answered yet.
        follow_up = send("so /26 would be 255.255.255.26 then?")["check"]
        assert follow_up is None or follow_up["question_id"] != check["question_id"]

    with Session(engine) as db:
        rows = db.scalars(select(Observation)).all()
    assert {(row.question_id, row.outcome, row.misconception_code, row.activity_source) for row in rows} == {
        (f"{QUIZ_3_ID}:mask-to-prefix", "incorrect", "prefix_to_mask_conversion", "practice")}
    assert len(rows) == 2

    lecturer = login(client, DEV_EMAIL)
    summary = client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/summary", headers=lecturer)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["data_provenance"] == ["module3"]
    assert "prefix_to_mask_conversion" in json.dumps(body)
    # The lecturer never sees chat text or student identifiers.
    text = json.dumps(body) + client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/insights", headers=lecturer).text
    assert "255.255.255.27. Is that right" not in text and "I think a /27" not in text
    assert MAYA not in text and IDRIS not in text


def test_memory_off_still_grades_but_records_nothing(app_client):
    client, engine, topic = app_client
    headers, _, send = start_chat(client, MAYA, topic, SHARE | {"collect_memory": False, "share_analytics": False})
    check = send(WRONG_MASK)["check"]
    result = answer(client, headers, check["question_id"], 1)
    assert (result["is_correct"], result["recorded"]) == (False, False)
    with Session(engine) as db:
        assert db.scalars(select(Observation)).all() == []


def test_a_check_answer_is_graded_once(app_client):
    client, _, topic = app_client
    headers, _, send = start_chat(client, MAYA, topic)
    check = send(WRONG_MASK)["check"]
    body = {"attempt_id": str(uuid4()), "question_id": check["question_id"], "selected": 0}
    assert client.post(COURSE + "/practice/checks", headers=headers, json=body).json()["is_correct"] is True
    again = client.post(COURSE + "/practice/checks", headers=headers, json=body | {"selected": 1})
    assert again.status_code == 409
    unknown = client.post(COURSE + "/practice/checks", headers=headers,
                          json=body | {"attempt_id": str(uuid4()), "question_id": f"{QUIZ_3_ID}:no-such"})
    assert unknown.status_code == 404
    bad_option = client.post(COURSE + "/practice/checks", headers=headers,
                             json=body | {"attempt_id": str(uuid4()), "selected": 9})
    assert bad_option.status_code == 422


@pytest.mark.parametrize("activity", [Activity.OFFICIAL_QUIZZES, Activity.MIDTERM_EXAMINATIONS,
                                      Activity.FINAL_EXAMINATIONS, Activity.INDIVIDUAL_ASSIGNMENTS,
                                      Activity.GROUP_PROJECTS])
def test_restricted_activities_never_get_a_check_question(activity):
    offered = CheckQuestion("q", "prompt", ("a", "b"))
    contracts = StudentAgentContracts(check_question=lambda *_: offered)
    assert suspected_code(contracts, activity, WRONG_MASK) is None
    code = suspected_code(contracts, Activity.LECTURE_REVISION, WRONG_MASK)
    assert code == "prefix_to_mask_conversion"
    assert check_question(None, contracts, None, code) is not None
    assert check_question(None, contracts, None, None) is None


def test_mentioned_values_keep_only_numbers_prefixes_and_addresses():
    values = mentioned_values("I think a /27 mask is 255.255.255.27. Is that right?",
                              "192.168.1.130/25 has a prefix length of 26 and a 20-bit mask, 30 hosts.")
    assert values == {"/27", "255.255.255.27", "192.168.1.130", "/25", "/26", "26", "/20", "20", "30"}
    assert mentioned_values("Thanks!", None) == frozenset()


def test_the_check_skips_answers_prefixes_and_addresses_the_conversation_mentioned(app_client):
    _, engine, _ = app_client
    code = "prefix_to_mask_conversion"
    with Session(engine) as db:
        maya = db.scalar(select(User.id).where(User.email == MAYA))
        enrollment = db.scalar(select(CourseEnrollment).where(CourseEnrollment.student_id == maya,
                                                              CourseEnrollment.course_id == DEMO_COURSE_ID))

        def pick(*texts):
            question = pick_check_question(db, enrollment, code, mentioned_values(*texts))
            return question and question.question_id.split(":", 1)[1]
        assert pick() == "mask-27"
        assert pick(WRONG_MASK) == "mask-to-prefix"  # The /27 prefix was mentioned.
        assert pick("The /27 mask is 255.255.255.224.") == "mask-to-prefix"
        assert pick("A mask of 255.255.255.224 has 27 network bits.") == "mask-to-prefix"  # Its answer was given.
        assert pick(WRONG_MASK, "/21 is 255.255.248.0") == "mask-26"  # Next, the check-only bank.
        assert pick(WRONG_MASK, "255.255.248.0", "/26 /28") == "mask-29"
        # No suitable question left: no check at all.
        assert pick(WRONG_MASK, "/21 /26 /28 /29 /20") is None


def test_a_follow_up_check_avoids_values_from_earlier_turns(app_client):
    client, _, topic = app_client
    headers, _, send = start_chat(client, MAYA, topic)
    first = send(WRONG_MASK)["check"]["question_id"]
    second = send("So a /21 mask is 255.255.255.21, and /26 is 255.255.255.26?")["check"]
    assert first == f"{QUIZ_3_ID}:mask-to-prefix"
    # The earlier /27 turn, and /21 and /26 in this one, rule out mask-27, mask-to-prefix and mask-26.
    assert second["question_id"] == f"{CHECK_BANK_ID}:mask-28"
    result = answer(client, headers, second["question_id"], 1)
    assert (result["is_correct"], result["recorded"]) == (False, True)
