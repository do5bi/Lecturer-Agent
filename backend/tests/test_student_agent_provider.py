import json

from anyio import run
import httpx2 as httpx
import pytest

from app.core.config import Settings
from app.integrations.ollama import OllamaFailure, OllamaLecturerAgentProvider
from app.integrations.student_ollama import OllamaStudentProvider
from app.modules.ai_agent.provider import Evidence, StudentPrompt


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
