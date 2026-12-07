import json
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from anyio import run
import httpx2 as httpx
import pytest

from app.core.config import Settings
from app.integrations.ollama import OllamaFailure, OllamaLecturerAgentProvider
from app.integrations.student_ollama import OllamaStudentProvider
from app.main import create_app
from app.modules.ai_agent.contracts import DEMO_COURSE_ID, DEMO_STUDENT_EMAIL
from app.modules.ai_agent.provider import Evidence, HistoryTurn, LearningSignal, StudentPrompt
from student_agent_demo import main as seed_demo
from test_courses import PASSWORD, login
from test_student_agent import course_agent_path


def prompt():
    return StudentPrompt(course_id="demo", question="كيف يعمل التوجيه؟", preference="examples",
                         sources=(Evidence(id="topic:demo", title="Routing", excerpt="Routing matches prefixes."),),
                         history=())


def adapter(handler):
    return OllamaStudentProvider(OllamaLecturerAgentProvider(
        Settings(ai_provider="ollama"), transport=httpx.MockTransport(handler),
    ))


def test_student_ollama_maps_citations_and_excludes_reasoning():
    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        data = json.loads(await request.aread())
        system, user = data["messages"]
        assert system["role"] == "system" and "course tutor" in system["content"]
        assert data["stream"] is False and "tools" not in data
        context = json.loads(user["content"])
        assert context["preference"] == "examples" and context["sources"][0]["id"] == "S1"
        return httpx.Response(200, json={"done": True, "done_reason": "stop", "message": {
            "role": "assistant", "thinking": "private reasoning",
            "content": json.dumps({"answer": "يستخدم التوجيه البادئات.", "citation_ids": ["S1"],
                                   "insufficient_evidence": False, "limitations": []}),
        }})

    reply = run(adapter(handler).respond, prompt())
    assert reply.citation_ids == ("topic:demo",)
    assert reply.provenance == "provider_output"
    assert "private reasoning" not in reply.model_dump_json()


@pytest.mark.parametrize(("error", "expected"), [(httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "offline")])
def test_student_ollama_preserves_structured_errors(error, expected):
    async def handler(request):
        raise error("transport failure", request=request)

    with pytest.raises(OllamaFailure) as failure:
        run(adapter(handler).respond, prompt())
    assert failure.value.code == expected


def test_student_ollama_wire_allows_a_general_explanation_with_no_course_citations():
    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        body = json.loads(await request.aread())
        context = json.loads(body["messages"][1]["content"])
        assert body["model"] == "qwen3:4b"
        assert "general knowledge" in body["messages"][0]["content"]
        assert context["sources"] == []
        assert context["history"][0]["answer"] == "Plants convert light into chemical energy."
        assert context["learning_signals"][0]["recent_outcomes"] == ["incorrect"]
        assert context["preference"] == "examples"
        assert body["format"]["properties"]["citation_ids"]["maxItems"] == 0
        content = {"answer": "General knowledge: a plant in shade receives less light.",
                   "citation_ids": [], "insufficient_evidence": True, "limitations": []}
        return httpx.Response(200, json={"done": True, "message": {
            "role": "assistant", "content": json.dumps(content),
        }})

    request = StudentPrompt(course_id="fictional", question="Can you give an example?", sources=(),
                            history=(HistoryTurn(question="Explain photosynthesis.",
                                                 answer="Plants convert light into chemical energy."),),
                            learning_signals=(LearningSignal(objective="Explain energy conversion",
                                                             recent_outcomes=("incorrect",)),),
                            preference="examples")
    reply = run(adapter(handler).respond, request)
    assert reply.provenance == "provider_output" and reply.insufficient_evidence
    assert reply.citation_ids == ()


def test_demo_wire_context_prioritizes_student_across_fresh_and_followup_turns(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTURER_AGENT_DATABASE_URL", f"sqlite:///{(tmp_path / 'demo.sqlite3').as_posix()}")
    monkeypatch.setenv("LECTURER_AGENT_MATERIAL_STORAGE_DIR", str(tmp_path / "materials"))
    monkeypatch.setenv("LECTURER_AGENT_STUDENT_AGENT_DEMO", "true")
    monkeypatch.setenv("LECTURER_AGENT_SESSION_COOKIE_SECURE", "false")
    monkeypatch.setenv("STUDENT_AGENT_DEMO_PASSWORD", PASSWORD)
    command.upgrade(Config("alembic.ini"), "head")
    seed_demo()

    requests = []

    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        body = json.loads(await request.aread())
        context = json.loads(body["messages"][-1]["content"])
        requests.append((body, context))
        # Scripted wire response only. The assertions below inspect the actual prompt.
        sources = context["sources"]
        reply = {"answer": "Understood.", "citation_ids": [sources[0]["id"]] if sources else [],
                 "insufficient_evidence": not bool(sources), "limitations": []}
        return httpx.Response(200, json={"done": True, "message": {
            "role": "assistant", "content": json.dumps(reply),
        }})

    with TestClient(create_app(Settings(), student_provider=adapter(handler))) as client:
        headers = login(client, DEMO_STUDENT_EMAIL)
        root = course_agent_path(DEMO_COURSE_ID) + "/conversations"

        def open_thread():
            response = client.post(root, headers=headers, json={})
            assert response.status_code == 201
            return f'{root}/{response.json()["id"]}/messages'

        def send(path, message):
            response = client.post(path, headers=headers, json={"request_id": str(uuid4()), "message": message})
            assert response.status_code == 200
            body, context = requests[-1]
            assert body["model"] == "qwen3:4b"
            assert context["question"] == message
            return body, context, response.json()

        first = open_thread()
        for message in ("Hey, how are you?", "talk like human"):
            wire, context, turn = send(first, message)
            assert len(context["history"]) == int(message == "talk like human")
            assert context["sources"] == []
            assert context["learning_signals"] == []
            assert turn["knowledge_basis"] == "general_knowledge"
            assert list(context)[-1] == "question"
            assert "latest student message" in wire["messages"][0]["content"]
            assert "numbered" not in wire["messages"][0]["content"]

        _, course, turn = send(first, "How does routing use destination prefixes?")
        assert course["sources"] and course["learning_signals"]
        assert turn["citations"]

        _, followup, _ = send(first, "Can you give me an example of that?")
        assert followup["history"][-1]["question"] == course["question"]
        assert followup["history"][-1]["answer"] == turn["reply"]["answer"]

        _, changed, _ = send(first, "Instead, can we discuss photosynthesis this time?")
        assert changed["history"] and not changed["sources"] and not changed["learning_signals"]

        _, fresh, _ = send(open_thread(), "talk like human")
        assert not fresh["history"] and not fresh["sources"] and not fresh["learning_signals"]
