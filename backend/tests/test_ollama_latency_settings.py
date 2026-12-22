"""Ollama latency settings: thread count, keep-alive and a smaller student reply schema."""
import json

from anyio import run
import httpx2 as httpx

from app.core import config
from app.core.config import Settings
from app.integrations.ollama import OllamaLecturerAgentProvider
from app.integrations.student_ollama import OllamaStudentProvider
from app.modules.ai_agent.provider import StudentPrompt


def test_default_threads_use_half_the_logical_cpus_within_4_to_8(monkeypatch):
    for cpus, expected in [(None, 4), (2, 4), (8, 4), (12, 6), (18, 8), (64, 8)]:
        monkeypatch.setattr(config.os, "cpu_count", lambda: cpus)
        assert config.default_threads() == expected


def test_defaults_keep_the_model_loaded_and_an_explicit_value_still_wins(monkeypatch):
    for name in ("LECTURER_AGENT_OLLAMA_KEEP_ALIVE", "LECTURER_AGENT_OLLAMA_THREADS"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert settings.ollama_keep_alive == "30m" and 4 <= settings.ollama_threads <= 8
    monkeypatch.setenv("LECTURER_AGENT_OLLAMA_THREADS", "3")
    assert Settings(_env_file=None).ollama_threads == 3


def test_student_chat_asks_for_no_limitations_and_sends_the_configured_options():
    seen = []

    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        seen.append(json.loads(await request.aread()))
        content = {"answer": "A subnet mask marks the network bits.", "citation_ids": [],
                   "insufficient_evidence": True, "limitations": []}
        return httpx.Response(200, json={"done": True, "message": {"role": "assistant", "content": json.dumps(content)}})

    settings = Settings(_env_file=None, ai_provider="ollama", ollama_threads=8, ollama_keep_alive="30m")
    provider = OllamaStudentProvider(OllamaLecturerAgentProvider(settings, transport=httpx.MockTransport(handler)))
    run(provider.respond, StudentPrompt(course_id="fictional", question="What is a mask?", sources=(), history=()))
    body = seen[0]
    assert body["format"]["properties"]["limitations"]["maxItems"] == 0
    assert body["options"]["num_thread"] == 8 and body["keep_alive"] == "30m" and body["think"] is False
