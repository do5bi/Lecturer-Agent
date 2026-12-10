"""Opt-in Student Agent smoke test against a local Ollama and fictional data."""

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from anyio import run
from fastapi.testclient import TestClient
import httpx2 as httpx

from app.core.config import REPOSITORY_ROOT, Settings
from app.integrations.ollama import OllamaFailure, OllamaLecturerAgentProvider
from app.main import create_app
from app.modules.ai_agent.contracts import DEMO_COURSE_ID, DEMO_STUDENT_EMAIL


GROUNDED_QUESTION = "Which matching destination prefix does a router select in this course?"
NO_EVIDENCE_QUESTION = "Which mineral gives amethyst its violet color?"
UNSUPPORTED_QUESTION = "What maximum routing table size does the routing topic specify?"
ROOT = f"/api/v1/student/courses/{DEMO_COURSE_ID}/agent"


class SmokeError(Exception):
    """A fixed diagnostic safe to print."""


class OutageTransport(httpx.AsyncBaseTransport):
    """Route to the real loopback server unless the smoke test injects an outage."""

    def __init__(self):
        self.offline = False
        self.transport: httpx.AsyncHTTPTransport | None = None

    async def handle_async_request(self, request):
        if self.offline:
            raise httpx.ConnectError("Injected connection failure.")
        # The exchange opens a client for each operation. Match that lifetime.
        if self.transport is None:
            self.transport = httpx.AsyncHTTPTransport()
        return await self.transport.handle_async_request(request)

    async def aclose(self):
        if self.transport is not None:
            await self.transport.aclose()
            self.transport = None


@dataclass
class Report:
    model: str
    results: list[str] = field(default_factory=list)

    def record(self, case: str, result: str, **details):
        self.results.append(result)
        print(json.dumps({"model": self.model, "case": case, "result": result, **details}), flush=True)

    def check(self, case: str, passed: bool, **details):
        self.record(case, "pass" if passed else "fail", **details)

    def finish(self) -> int:
        counts = {result: self.results.count(result) for result in ("pass", "fail", "skip")}
        print(json.dumps({"model": self.model, "summary": counts}), flush=True)
        return int(bool(counts["fail"]))


def seed_demo(data: Path, password: str) -> Settings:
    config = {
        "LECTURER_AGENT_DATABASE_URL": f"sqlite:///{(data / 'demo.sqlite3').as_posix()}",
        "LECTURER_AGENT_MATERIAL_STORAGE_DIR": str(data / "materials"),
        "LECTURER_AGENT_STUDENT_AGENT_DEMO": "true",
        "LECTURER_AGENT_AI_PROVIDER": "ollama",
        "LECTURER_AGENT_SESSION_COOKIE_SECURE": "false",
        "STUDENT_AGENT_DEMO_PASSWORD": password,
        "PYTHONPATH": str(REPOSITORY_ROOT / "backend"),
    }
    for args in (("-m", "alembic", "upgrade", "head"), ("tests/student_agent_demo.py",)):
        subprocess.run([sys.executable, *args], cwd=REPOSITORY_ROOT / "backend", env=os.environ | config,
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    settings = Settings(database_url=config["LECTURER_AGENT_DATABASE_URL"], material_storage_dir=data / "materials",
                        student_agent_demo=True, ai_provider="ollama", session_cookie_secure=False)
    if settings.student_ollama_model is not None:
        settings = settings.model_copy(update={"ollama_model": settings.student_ollama_model, "student_ollama_model": None})
    return settings


@dataclass
class Conversation:
    client: TestClient
    path: str
    headers: dict[str, str]

    @classmethod
    def open(cls, client: TestClient, password: str):
        login = client.post("/api/v1/auth/login", headers={"X-Lecturer-Request": "1"},
                            json={"email": DEMO_STUDENT_EMAIL, "password": password})
        if login.status_code != 200:
            raise SmokeError("fictional_sign_in_failed")
        headers = {"X-CSRF-Token": login.json()["csrf_token"]}
        created = client.post(ROOT + "/conversations", headers=headers, json={"title": "Fictional live smoke"})
        if created.status_code != 201:
            raise SmokeError("fictional_activity_denied")
        return cls(client, ROOT + "/conversations/" + created.json()["id"], headers)

    def send(self, message=GROUNDED_QUESTION, request_id=None):
        return self.client.post(self.path + "/messages", headers=self.headers,
                                json={"request_id": request_id or str(uuid4()), "message": message})

    def turn_count(self):
        response = self.client.get(self.path)
        if response.status_code != 200:
            raise SmokeError("fictional_history_unavailable")
        return len(response.json()["items"])

    def grounded(self, response):
        if response.status_code != 200:
            return False
        turn = response.json()
        reply = turn["reply"]
        if (not reply or reply["provenance"] != "provider_output" or reply["insufficient_evidence"]
                or "longest" not in reply["answer"].casefold() or "prefix" not in reply["answer"].casefold()
                or not turn["citations"]):
            return False
        supporting_excerpt = False
        for citation in turn["citations"]:
            evidence = self.client.get(f"{self.path}/turns/{turn['id']}/citations/{citation['id']}")
            if evidence.status_code != 200:
                return False
            supporting_excerpt |= "longest matching prefix" in evidence.json()["excerpt"].casefold()
        return supporting_excerpt


def status_of(exchange):
    return run(exchange.status).state


async def resident(exchange):
    try:
        async with exchange.client() as client:
            data = await exchange.json_request(client, "GET", "/api/ps")
        models = data.get("models")
        if not isinstance(models, list):
            return None
        return any(isinstance(model, dict) and exchange.model in (model.get("name"), model.get("model"))
                   for model in models)
    except OllamaFailure:
        return None


def timed_grounded(report, conversation, case):
    start = monotonic()
    response = conversation.send()
    elapsed = round(monotonic() - start, 3)
    report.check(case, conversation.grounded(response), http_status=response.status_code,
                 seconds=elapsed)


def verify_missing_model(report, settings, password):
    # A unique, syntactically valid tag uses the real /api/tags lookup without
    # pulling a model or changing the configured model on the running app.
    missing = Settings(**(settings.model_dump() | {"ollama_model": f"smoke-absent-{uuid4().hex}:test"}))
    exchange = OllamaLecturerAgentProvider(missing)
    state = status_of(exchange)
    with TestClient(create_app(missing, lecturer_provider=exchange), raise_server_exceptions=False) as client:
        conversation = Conversation.open(client, password)
        response = conversation.send()
        report.check("missing_model", state == "model_missing" and response.status_code == 503
                     and conversation.turn_count() == 0, provider_state=state, http_status=response.status_code)


def verify_outage(report, conversation, exchange, transport, manual):
    before = conversation.turn_count()
    request_id = str(uuid4())
    if manual:
        input("Stop the local Ollama server, then press Enter to test the outage. ")
    else:
        transport.offline = True
    try:
        state = status_of(exchange)
        response = conversation.send(request_id=request_id) if state == "offline" else None
        failed_cleanly = response is not None and response.status_code == 503 and conversation.turn_count() == before
        report.check("ollama_unavailable", failed_cleanly, provider_state=state,
                     http_status=response.status_code if response is not None else None,
                     mode="manual" if manual else "injected_connection_error")
    finally:
        transport.offline = False

    if manual:
        input("Restart the local Ollama server, then press Enter when it is ready. ")
    state = status_of(exchange)
    if not failed_cleanly or state != "ready":
        report.record("recovery", "fail", provider_state=state)
        return
    recovered = conversation.send(request_id=request_id)
    replay = conversation.send(request_id=request_id)
    report.check("recovery", conversation.grounded(recovered) and replay.status_code == 200
                 and recovered.json()["id"] == replay.json()["id"] and conversation.turn_count() == before + 1,
                 http_status=recovered.status_code)


def verify_casual_conversation(report, client, password):
    conversation = Conversation.open(client, password)
    for case, message in (("greeting", "Hey, how are you?"), ("style_request", "talk like human")):
        response = conversation.send(message)
        turn = response.json() if response.status_code == 200 else None
        reply = turn["reply"] if turn else None
        unsolicited = ("routing", "prefix", "net302", "subnet")
        report.check(case, bool(reply and reply["provenance"] == "provider_output"
                     and turn["knowledge_basis"] == "general_knowledge" and not turn["citations"]
                     and not any(topic in reply["answer"].casefold() for topic in unsolicited)),
                     http_status=response.status_code)


def verify(report, settings, password, manual):
    transport = OutageTransport()
    exchange = OllamaLecturerAgentProvider(settings, transport=transport)
    state = status_of(exchange)
    report.check("configured_model_ready", state == "ready", provider_state=state)
    with TestClient(create_app(settings, lecturer_provider=exchange), raise_server_exceptions=False) as client:
        conversation = Conversation.open(client, password)
        if state in {"offline", "model_missing"}:
            response = conversation.send()
            report.check("ollama_unavailable" if state == "offline" else "missing_model",
                         response.status_code == 503 and conversation.turn_count() == 0,
                         provider_state=state, http_status=response.status_code, mode="actual")
        if state != "ready":
            for case in ("grounded_answer", "cold_start", "warm_response", "no_matching_evidence",
                         "insufficient_evidence", "recovery", "greeting", "style_request"):
                report.record(case, "skip", reason="configured_model_not_ready")
            if state != "model_missing":
                report.record("missing_model", "skip", reason="ollama_not_ready")
            if state != "offline":
                report.record("ollama_unavailable", "skip", reason="ollama_not_ready")
            return

        initially_resident = run(resident, exchange)
        if initially_resident is not False:
            report.record("cold_start", "skip",
                          reason="model_already_resident" if initially_resident else "residency_unknown")
        timed_grounded(report, conversation, "cold_start" if initially_resident is False else "grounded_answer")
        warm = run(resident, exchange)
        if warm is True:
            timed_grounded(report, conversation, "warm_response")
        else:
            report.record("warm_response", "skip", reason="model_not_confirmed_resident")

        response = conversation.send(NO_EVIDENCE_QUESTION)
        turn = response.json() if response.status_code == 200 else None
        report.check("no_matching_evidence", bool(turn and turn["reply"]
                     and turn["reply"]["provenance"] == "provider_output" and turn["reply"]["insufficient_evidence"]
                     and turn["knowledge_basis"] == "general_knowledge"
                     and not turn["citations"]), http_status=response.status_code)
        response = conversation.send(UNSUPPORTED_QUESTION)
        turn = response.json() if response.status_code == 200 else None
        report.check("insufficient_evidence", bool(turn and turn["reply"]
                     and turn["reply"]["provenance"] == "provider_output" and turn["reply"]["insufficient_evidence"]),
                     http_status=response.status_code)
        verify_missing_model(report, settings, password)
        verify_outage(report, conversation, exchange, transport, manual)
        verify_casual_conversation(report, client, password)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual-outage", action="store_true",
                        help="Pause for a real local server stop and restart instead of injecting a connection error.")
    options = parser.parse_args()
    try:
        config = Settings()
        model = config.student_ollama_model or config.ollama_model
    except (ValueError, OSError):
        print(json.dumps({"case": "configuration", "result": "fail"}), flush=True)
        return 1
    report = Report(model)
    local = REPOSITORY_ROOT / ".local"
    try:
        local.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="student-ollama-live-", dir=local) as scratch:
            password = token_urlsafe(32)
            verify(report, seed_demo(Path(scratch), password), password, options.manual_outage)
    except SmokeError as error:
        report.record("smoke_runner", "fail", reason=str(error))
    except (KeyboardInterrupt, EOFError):
        report.record("smoke_runner", "fail", reason="interrupted")
    except Exception as error:
        # No traceback, response body, model answer or input values in the report.
        report.record("smoke_runner", "fail", reason=type(error).__name__)
    return report.finish()


if __name__ == "__main__":
    raise SystemExit(main())
