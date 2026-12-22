"""Module 4 tests: deterministic rules, privacy suppression, replay, fresh-question impact and API roles.

All data here is fictional or SYNTHETIC.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.analytics import engine
from app.modules.analytics.adapters import map_module3_event
from app.modules.analytics.seed import STORY, seed_synthetic
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)


T0 = datetime(2026, 9, 7, 10)
GRAPH = engine.Graph([engine.Concept(key, key.title()) for key in ("binary", "ip", "mask", "subnet")],
                     [("binary", "ip"), ("binary", "mask"), ("ip", "subnet"), ("mask", "subnet")])
SHARE = engine.Consent(share_progress=True, share_misconceptions=True)


def ev(student, concept, question, correct, day, misconception=None):
    return engine.Evidence(student, concept, "quiz", question, correct, misconception, T0 + timedelta(days=day))


def test_mastery_is_recency_weighted_and_needs_two_attempts():
    assert engine.mastery([ev("s", "mask", "q1", True, 0)]) is None
    # Newest first: correct (1.0), wrong (0.8), wrong (0.64) -> 1 / 2.44.
    value = engine.mastery([ev("s", "mask", "q1", False, 0), ev("s", "mask", "q2", False, 1), ev("s", "mask", "q3", True, 2)])
    assert value == pytest.approx(1 / 2.44)
    assert engine.level(value) == "weak" and engine.level(0.5) == "developing" and engine.level(0.75) == "strong"
    assert engine.level(None) == "not_assessed"


def test_status_and_root_cause_rules():
    scores = {"binary": 0.9, "ip": 0.9, "mask": 0.3, "subnet": 0.2}
    assert engine.status(scores) == "need_support"
    assert engine.status({"binary": 0.6, "ip": None, "mask": None, "subnet": None}) == "on_track"
    assert engine.root_causes(scores, GRAPH) == [engine.RootCause("likely_cause", "mask", "subnet")]
    unverified = engine.root_causes({"binary": None, "ip": 0.9, "mask": 0.3, "subnet": None}, GRAPH)
    assert unverified == [engine.RootCause("verify_first", "binary", "mask")]


def weak_mask(student, start=0):
    return [ev(student, "mask", f"m{start + i}", False, start + i, "prefix_to_mask_conversion") for i in range(3)]


def strong_mask(student):
    return [ev(student, "mask", f"m{i}", True, i) for i in range(3)]


def test_small_groups_are_suppressed_and_non_sharing_students_excluded():
    evidence = weak_mask("a") + strong_mask("b") + strong_mask("c") + weak_mask("hidden")
    consent = {"a": SHARE, "b": SHARE, "c": SHARE}  # "hidden" did not consent.
    view = engine.class_view(evidence, GRAPH, ["a", "b", "c", "hidden"], consent, T0 + timedelta(days=10), min_group=2)
    assert view.enrolled == 4 and view.sharing == 3
    # One student needs support: suppressed, and on_track is hidden too so it cannot be derived.
    assert view.need_support is None and view.on_track is None
    assert view.mastery["mask"]["assessed"] == 3 and view.mastery["mask"]["value"] == pytest.approx(2 / 3, abs=0.001)
    assert view.mastery["subnet"]["level"] == "not_assessed"
    assert view.common_errors == []  # Only one sharing student shows the error.
    solo = engine.class_view(strong_mask("a"), GRAPH, ["a", "b"], {"a": SHARE, "b": SHARE}, T0 + timedelta(days=10), 2)
    assert solo.mastery["mask"]["level"] == "suppressed" and solo.mastery["mask"]["value"] is None


def test_common_errors_use_a_21_day_window_and_return_counts_only():
    as_of = T0 + timedelta(days=40)
    evidence = weak_mask("a", 0) + weak_mask("b", 30) + weak_mask("c", 30)
    consent = {sid: SHARE for sid in "abc"}
    view = engine.class_view(evidence, GRAPH, list("abc"), consent, as_of, min_group=2)
    assert view.common_errors == [{"concept_id": "mask", "misconception": "prefix_to_mask_conversion", "students": 2}]
    no_errors = {**consent, "c": engine.Consent(share_progress=True, share_misconceptions=False)}
    assert engine.class_view(evidence, GRAPH, list("abc"), no_errors, as_of, 2).common_errors == []


def test_as_of_replays_only_earlier_evidence():
    evidence = weak_mask("a") + weak_mask("b") + [ev(s, "mask", f"late{i}", True, 20 + i) for s in "ab" for i in range(6)]
    consent = {sid: SHARE for sid in "ab"}
    early = engine.class_view(evidence, GRAPH, ["a", "b"], consent, T0 + timedelta(days=5), 2)
    late = engine.class_view(evidence, GRAPH, ["a", "b"], consent, T0 + timedelta(days=40), 2)
    assert early.need_support == 2 and early.mastery["mask"]["level"] == "weak"
    assert late.on_track == 2 and late.need_support == 0 and late.mastery["mask"]["level"] == "strong"


def test_impact_counts_only_fresh_questions_after_the_intervention():
    start = T0 + timedelta(days=10)
    evidence = weak_mask("a") + [
        ev("a", "mask", "m0", True, 11), ev("a", "mask", "m1", True, 12),  # Repeats: not fresh.
        ev("a", "mask", "new1", True, 13), ev("a", "mask", "new2", False, 14), ev("a", "mask", "new3", True, 15),
        ev("a", "mask", "new4", True, 30),  # After as_of: ignored.
    ]
    result = engine.impact(evidence, "mask", ["a"], start, T0 + timedelta(days=20))
    row = result["students"][0]
    assert row["label"] == "Student A" and row["fresh_attempts"] == 3
    assert row["pre"] == 0.0 and row["post"] == pytest.approx((1 + 0.64) / 2.44, abs=0.001)
    assert row["normalized_gain"] == row["post"]  # (post - 0) / (1 - 0)
    assert "not statistical proof" in result["caveat"]
    assert engine.normalized_gain(1.0, 1.0) is None


def test_module3_event_maps_to_evidence_shape():
    row = map_module3_event({"event_id": "e1", "subject": "agent", "objective_id": "o", "outcome": "incorrect",
                             "misconception_code": "prefix_confusion", "occurred_at": "2026-12-02T10:30:00Z"},
                            "student-1", "concept-1")
    assert row["question_id"] == "m3:e1" and row["correct"] is False and row["source"] == "practice"
    assert row["misconception"] == "prefix_confusion" and row["ts"] == datetime(2026, 12, 2, 10, 30)


def test_module3_event_question_id_and_source_are_read_when_present():
    event = {"event_id": "e2", "subject": "agent", "objective_id": "o", "outcome": "correct", "misconception_code": None,
             "occurred_at": "2026-12-02T10:30:00Z", "question_id": "quiz-1:network", "source": "quiz"}
    row = map_module3_event(event, "student-1", "concept-1")
    assert row["question_id"] == "quiz-1:network" and row["source"] == "quiz"
    assert map_module3_event({**event, "source": "chat"}, "student-1", "concept-1")["source"] == "practice"
    assert map_module3_event({**event, "source": None}, "student-1", "concept-1")["source"] == "practice"


def test_all_four_concepts_map_to_net302_objectives(store, monkeypatch):
    from app.modules.analytics.models import AnalyticsConcept
    from app.modules.analytics.seed import ensure_graph

    _, db_engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(db_engine) as db:
        seed(db)
        ensure_graph(db, DEMO_COURSE_ID)
        db.commit()
        mapped = dict(db.execute(select(AnalyticsConcept.key, AnalyticsConcept.objective_id)
                                 .where(AnalyticsConcept.course_id == DEMO_COURSE_ID)).all())
    assert set(mapped) == {"binary", "ip", "mask", "subnet"}
    assert all(mapped.values()) and len(set(mapped.values())) == 4


@pytest.fixture
def demo(store, monkeypatch, test_hash):
    settings, db_engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(db_engine) as db:
        seed(db)
        students = dict(db.execute(select(User.email, User.id).where(User.email.in_(list(STORY)))).all())
        db.execute(update(User).where(User.email == "maya.chen@example.test").values(password_hash=test_hash))
        db.commit()
        assert seed_synthetic(db, DEMO_COURSE_ID, students) > 0
    with TestClient(create_app(settings)) as client:
        yield client, students


def get(client, view, as_of):
    response = client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/{view}", params={"as_of": as_of})
    assert response.status_code == 200, response.text
    return response.json()


def test_api_replays_story_and_measures_impact(demo):
    client, students = demo
    csrf = login(client, DEV_EMAIL)
    weeks = [item["as_of"] for item in client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/snapshots").json()]
    assert weeks == ["2026-09-27", "2026-10-25", "2026-11-29"]

    week3 = get(client, "summary", weeks[0])
    levels = {item["name"]: item["level"] for item in week3["concepts"]}
    assert week3["need_support"] == 2 and week3["on_track"] is None and week3["data_provenance"] == ["synthetic"]
    assert levels["Subnet masks"] == "weak" and levels["Subnetting"] == "not_assessed"

    week7 = get(client, "summary", weeks[1])
    assert [(row["prerequisite"]["name"], row["concept"]["name"]) for row in week7["root_causes"]] == [("Subnet masks", "Subnetting")]
    insight = get(client, "insights", weeks[1])["insights"][0]
    assert insight["kind"] == "root_cause" and insight["concept"]["name"] == "Subnet masks"
    node = next(item for item in get(client, "knowledge-map", weeks[1])["nodes"] if item["name"] == "Subnetting")
    assert node["root_cause"]["prerequisite"]["name"] == "Subnet masks" and node["suggestion"]["insight_id"] == insight["id"]

    body = {"course_id": DEMO_COURSE_ID, "insight_id": insight["id"], "as_of": weeks[1]}
    assert client.post("/api/v1/analytics/interventions", json=body).status_code == 403  # CSRF required.
    created = client.post("/api/v1/analytics/interventions", json=body, headers=csrf)
    assert created.status_code == 201 and created.json()["targets"] == 2
    assert client.post("/api/v1/analytics/interventions", json=body, headers=csrf).json()["id"] == created.json()["id"]
    stale = client.post("/api/v1/analytics/interventions", headers=csrf, json=body | {"as_of": weeks[2]})
    assert stale.status_code == 409

    path = f"/api/v1/analytics/interventions/{created.json()['id']}/impact"
    assert client.get(path, params={"as_of": weeks[1]}).json()["class_post"] is None
    impact = client.get(path, params={"as_of": weeks[2]}).json()
    assert impact["class_pre"] == pytest.approx(0.244, abs=0.001) and impact["class_post"] == pytest.approx(0.756, abs=0.001)
    assert impact["normalized_gain"] > 0.5 and all(row["fresh_attempts"] == 4 for row in impact["students"])

    week12 = get(client, "summary", weeks[2])
    assert week12["on_track"] == 3 and week12["need_support"] == 0
    # The lecturer only ever receives aggregates and pseudonymous labels.
    for text in (str(week7), str(get(client, "insights", weeks[1])), str(impact)):
        assert not any(student_id in text for student_id in students.values())


def test_api_roles_and_student_own_progress(demo):
    client, students = demo
    login(client, "second@example.test")
    assert client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/summary").status_code == 404
    login(client, "maya.chen@example.test")
    assert client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/summary").status_code == 403
    own = client.get(f"/api/v1/student/courses/{DEMO_COURSE_ID}/progress", params={"as_of": "2026-10-25"})
    assert own.status_code == 200
    data = own.json()
    assert data["data_provenance"] == ["synthetic"]
    assert data["status"] == "need_support"
    assert {item["name"]: item["level"] for item in data["concepts"]}["Subnet masks"] == "weak"
    assert any("Subnet masks" in tip for tip in data["suggestions"])
    login(client, "student@example.test")  # Not enrolled in the course.
    assert client.get(f"/api/v1/student/courses/{DEMO_COURSE_ID}/progress").status_code == 404
    login(client, DEV_EMAIL)
    assert client.get(f"/api/v1/student/courses/{DEMO_COURSE_ID}/progress").status_code == 403


def test_module3_sharing_choice_is_course_scoped_and_revocable(store, monkeypatch, test_hash):
    """Real Module 3 attempts reach analytics only while the student shares; turning it off removes them."""
    from uuid import uuid4

    from app.modules.ai_agent.learning import VerifiedAttempt, record_verified_attempt
    from app.modules.analytics.models import AnalyticsConcept
    from app.modules.analytics.seed import ensure_graph

    settings, db_engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    emails = ("maya.chen@example.test", "idris.rahman@example.test")
    with Session(db_engine) as db:
        seed(db)
        ensure_graph(db, DEMO_COURSE_ID)  # Concept graph only: no synthetic evidence.
        db.execute(update(User).where(User.email.in_(emails)).values(password_hash=test_hash))
        db.commit()
        objective = db.scalar(select(AnalyticsConcept.objective_id).where(
            AnalyticsConcept.course_id == DEMO_COURSE_ID, AnalyticsConcept.key == "mask"))
        ids = dict(db.execute(select(User.email, User.id).where(User.email.in_(emails))).all())
    agent = f"/api/v1/student/courses/{DEMO_COURSE_ID}/agent"

    def share(client, email, value):
        headers = login(client, email)
        assert client.put(agent, headers=headers).status_code == 200
        assert client.put(agent + "/preferences", headers=headers, json={
            "study_style": None, "collect_memory": True, "share_lecturer": False, "share_analytics": value,
        }).status_code == 200

    with TestClient(create_app(settings)) as client:
        for email in emails:
            share(client, email, True)
            with Session(db_engine) as db:
                for outcome, code in (("incorrect", "prefix_to_mask_conversion"), ("correct", None)):
                    record_verified_attempt(db, ids[email], DEMO_COURSE_ID, "student_learning", VerifiedAttempt(
                        attempt_id=uuid4(), objective_id=objective, outcome=outcome, misconception_code=code,
                        observed_at=datetime.now(UTC) - timedelta(hours=1), provenance="demo",
                        question_id=f"quiz-1:{outcome}", source="quiz"))
                db.commit()
        login(client, DEV_EMAIL)
        summary = client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/summary").json()
        assert summary["data_provenance"] == ["module3"]
        assert summary["sharing"] == 2 and summary["common_errors"][0]["students"] == 2
        with Session(db_engine) as db:
            from app.modules.analytics.models import AnalyticsEvidence
            rows = db.scalars(select(AnalyticsEvidence)).all()
        assert {(row.question_id, row.source) for row in rows} == {("quiz-1:incorrect", "quiz"), ("quiz-1:correct", "quiz")}

        share(client, emails[1], False)
        login(client, DEV_EMAIL)
        summary = client.get(f"/api/v1/analytics/courses/{DEMO_COURSE_ID}/summary").json()
        assert summary["sharing"] == 1
        assert summary["common_errors"] == []
        assert {c["name"]: c["value"] for c in summary["concepts"]}["Subnet masks"] is None


def test_student_progress_shows_latest_module3_attempts_without_the_lecturer(store, monkeypatch, test_hash):
    """The student's own view refreshes from Module 3, and still honors analytics sharing."""
    from uuid import uuid4

    from app.modules.ai_agent.learning import VerifiedAttempt, record_verified_attempt
    from app.modules.analytics.models import AnalyticsConcept
    from app.modules.analytics.seed import ensure_graph

    settings, db_engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    email = "maya.chen@example.test"
    with Session(db_engine) as db:
        seed(db)
        ensure_graph(db, DEMO_COURSE_ID)
        db.execute(update(User).where(User.email == email).values(password_hash=test_hash))
        db.commit()
        objective = db.scalar(select(AnalyticsConcept.objective_id).where(
            AnalyticsConcept.course_id == DEMO_COURSE_ID, AnalyticsConcept.key == "mask"))
        student_id = db.scalar(select(User.id).where(User.email == email))
    base = f"/api/v1/student/courses/{DEMO_COURSE_ID}"

    def mask_attempts(client):
        data = client.get(base + "/progress").json()
        return data["data_provenance"], {c["name"]: c["attempts"] for c in data["concepts"]}["Subnet masks"]

    with TestClient(create_app(settings)) as client:
        headers = login(client, email)
        assert client.put(base + "/agent", headers=headers).status_code == 200
        preferences = {"study_style": None, "collect_memory": True, "share_lecturer": False, "share_analytics": False}
        assert client.put(base + "/agent/preferences", headers=headers, json=preferences).status_code == 200
        with Session(db_engine) as db:
            for _ in range(2):
                record_verified_attempt(db, student_id, DEMO_COURSE_ID, "student_learning", VerifiedAttempt(
                    attempt_id=uuid4(), objective_id=objective, outcome="incorrect", misconception_code="wrong_block_size",
                    observed_at=datetime.now(UTC) - timedelta(minutes=5), provenance="demo"))
            db.commit()
        assert mask_attempts(client) == ([], 0)  # Not shared with analytics: nothing is released.
        assert client.put(base + "/agent/preferences", headers=headers,
                          json={**preferences, "share_analytics": True}).status_code == 200
        assert mask_attempts(client) == (["module3"], 2)  # No lecturer visit needed.


def test_intervention_impact_on_real_practice_evidence(store, monkeypatch, test_hash):
    """No synthetic data: wrong quiz answers, lecturer approval, fresh questions, then impact."""
    from uuid import uuid4

    from app.modules.analytics.models import AnalyticsEvidence
    from app.modules.analytics.seed import ensure_graph
    from app.modules.student.practice import QUIZ_3_ID, QUIZ_ID, QUIZZES

    settings, db_engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    students = ("maya.chen@example.test", "idris.rahman@example.test")
    with Session(db_engine) as db:
        seed(db)
        ensure_graph(db, DEMO_COURSE_ID)  # Concept graph only.
        db.execute(update(User).where(User.email.in_(students + (DEV_EMAIL,))).values(password_hash=test_hash))
        db.commit()
    base = f"/api/v1/student/courses/{DEMO_COURSE_ID}"
    analytics = f"/api/v1/analytics/courses/{DEMO_COURSE_ID}"

    def take(client, headers, quiz_id, overrides=None):
        answers = {item.question.id: item.correct for item in QUIZZES[quiz_id][1]} | (overrides or {})
        response = client.post(f"{base}/practice/{quiz_id}/attempts", headers=headers,
                               json={"attempt_id": str(uuid4()), "answers": answers})
        assert response.status_code == 200, response.text

    with TestClient(create_app(settings)) as client:
        for email in students:  # Before: the same mask question twice, wrong (16 hosts -> wrong_block_size).
            headers = login(client, email)
            assert client.put(base + "/agent", headers=headers).status_code == 200
            assert client.put(base + "/agent/preferences", headers=headers, json={
                "study_style": None, "collect_memory": True, "share_lecturer": False, "share_analytics": True,
            }).status_code == 200
            take(client, headers, QUIZ_ID, {"hosts": 0})
            take(client, headers, QUIZ_ID, {"hosts": 0})

        headers = login(client, DEV_EMAIL)
        insights = client.get(analytics + "/insights").json()["insights"]
        mask = next(item for item in insights if item["concept"]["name"] == "Subnet masks")
        approved = client.post("/api/v1/analytics/interventions", headers=headers,
                               json={"course_id": DEMO_COURSE_ID, "insight_id": mask["id"]})
        assert approved.status_code == 201, approved.text
        intervention = approved.json()
        assert intervention["targets"] == 2

        for email in students:  # After: three fresh mask questions from the third quiz, all correct.
            take(client, login(client, email), QUIZ_3_ID)

        login(client, DEV_EMAIL)
        impact = client.get(f"/api/v1/analytics/interventions/{intervention['id']}/impact").json()
        assert client.get(analytics + "/summary").json()["data_provenance"] == ["module3"]
    assert impact["paired"] == 2, impact["students"]
    assert all(row["fresh_attempts"] == 3 and row["pre"] == 0 and row["post"] == 1 for row in impact["students"])
    assert impact["class_pre"] == 0 and impact["class_post"] == 1 and impact["normalized_gain"] == 1
    with Session(db_engine) as db:
        assert {row.provenance for row in db.scalars(select(AnalyticsEvidence))} == {"module3"}
