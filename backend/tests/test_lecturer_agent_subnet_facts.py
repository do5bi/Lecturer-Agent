"""The lecturer agent uses the student agent's subnet check: computed values in, contradictions out."""
import json

import pytest
from fastapi.testclient import TestClient

from app.integrations.lecturer_agent import LecturerAgentReply
from app.main import create_app
from test_courses import create_course, login, store, test_hash  # noqa: F401  (pytest fixtures)
from test_lecturer_agent import create_thread, send

QUESTION = "How should I explain the /27 subnet mask to my class?"


class Scripted:
    mode = "model"

    def __init__(self, *messages):
        self.messages = list(messages)
        self.requests = []

    async def respond(self, request):
        self.requests.append(request)
        return LecturerAgentReply(message=self.messages.pop(0), provenance="provider_output", insufficient_evidence=True)


@pytest.fixture
def ask(store, tmp_path):
    settings, _ = store
    settings = settings.model_copy(update={"material_storage_dir": tmp_path / "materials", "ai_provider": "disabled"})

    def run(provider, question=QUESTION):
        with TestClient(create_app(settings, lecturer_provider=provider)) as client:
            csrf = login(client)
            url = create_thread(client, csrf, create_course(client, csrf))
            return send(client, csrf, url, question)
    return run


def test_the_model_gets_the_computed_values_and_a_correct_reply_is_kept(ask):
    provider = Scripted("A /27 mask is 255.255.255.224. Show the 3 extra network bits on the board.")
    answer = ask(provider)
    assert answer["mode"] == "model" and "255.255.255.224" in answer["message"]
    assert len(provider.requests) == 1
    facts = json.loads(provider.requests[0].context_json)["computed_facts"]
    assert any("255.255.255.224" in line for line in facts)
    assert "computed_facts" in provider.requests[0].system_instruction


def test_a_wrong_mask_is_retried_once_with_a_correction(ask):
    provider = Scripted("A /27 mask is 255.255.255.192.", "A /27 mask is 255.255.255.224.")
    answer = ask(provider)
    assert answer["mode"] == "model" and "255.255.255.224" in answer["message"] and "192" not in answer["message"]
    assert len(provider.requests) == 2 and "contradicts computed_facts" in provider.requests[1].system_instruction


def test_two_wrong_replies_show_the_computed_values_and_never_the_wrong_one(ask):
    provider = Scripted("A /27 mask is 255.255.255.192.", "A /27 has 32 usable hosts.")
    answer = ask(provider)
    assert answer["mode"] == "evidence" and answer["insufficient_evidence"] is True
    assert "255.255.255.224" in answer["message"] and "255.255.255.192" not in answer["message"]
    assert "32 usable" not in answer["message"]


def test_a_reply_that_states_no_value_is_not_treated_as_wrong(ask):
    provider = Scripted("Start with the binary of the last octet, then let students count the network bits.")
    answer = ask(provider)
    assert answer["mode"] == "model" and len(provider.requests) == 1


def test_questions_without_subnet_values_are_unchanged(ask):
    provider = Scripted("Use a short routing table activity.")
    answer = ask(provider, "How can I introduce routing tables?")
    assert answer["mode"] == "model"
    assert "computed_facts" not in json.loads(provider.requests[0].context_json)
