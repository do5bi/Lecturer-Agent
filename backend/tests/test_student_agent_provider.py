import json
from time import perf_counter
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from anyio import run
import httpx2 as httpx
import pytest

from app.core.config import Settings
from app.integrations.ollama import OllamaFailure, OllamaLecturerAgentProvider, hide_source_labels
from app.integrations.student_ollama import OllamaStudentProvider
from app.main import create_app
from app.modules.ai_agent.contracts import DEMO_COURSE_ID, DEMO_STUDENT_EMAIL
from app.modules.ai_agent.provider import Evidence, HistoryTurn, LearningSignal, StudentPrompt
from diagnose_student_ollama import check_answer, complete_response, final_message, python_lesson, python_variable_example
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


def unpack_chat(body):
    latest = body["messages"][-1]["content"]
    assert latest.endswith("\n/no_think")
    latest = latest.removesuffix("\n/no_think")
    label = "Optional reference data (JSON): "
    if latest.startswith(label):
        encoded, latest = latest[len(label):].split("\n\nCurrent student message:\n", 1)
        context = json.loads(encoded)
    else:
        context = {}
    assert body["messages"][-1]["role"] == "user"
    return latest, context, body["messages"][1:-1]


def test_student_ollama_maps_citations_and_excludes_reasoning():
    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        data = json.loads(await request.aread())
        system, user = data["messages"]
        assert system["role"] == "system" and "Personal Student Agent" in system["content"]
        assert data["stream"] is False and "tools" not in data
        latest, context, history = unpack_chat(data)
        assert latest == prompt().question and not history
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
        latest, context, history = unpack_chat(body)
        assert body["model"] == "qwen3:4b"
        assert "general knowledge" in body["messages"][0]["content"]
        assert "sources" not in context
        assert latest == "Can you give an example?"
        assert history == [
            {"role": "user", "content": "Explain photosynthesis."},
            {"role": "assistant", "content": "Plants convert light into chemical energy."},
        ]
        assert body["think"] is False and "/no_think" not in body["messages"][0]["content"]
        assert context["learning_signals"][0]["recent_outcomes"] == ["incorrect"]
        assert context["preference"] == "examples"
        assert body["format"]["properties"]["citation_ids"]["maxItems"] == 0
        assert "const" not in body["format"]["properties"]["insufficient_evidence"]
        content = {"answer": "General knowledge: a plant in shade receives less light.",
                   "citation_ids": [], "insufficient_evidence": False, "limitations": []}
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
    assert reply.provenance == "provider_output" and not reply.insufficient_evidence
    assert reply.citation_ids == ()


def seed_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTURER_AGENT_DATABASE_URL", f"sqlite:///{(tmp_path / 'demo.sqlite3').as_posix()}")
    monkeypatch.setenv("LECTURER_AGENT_MATERIAL_STORAGE_DIR", str(tmp_path / "materials"))
    monkeypatch.setenv("LECTURER_AGENT_STUDENT_AGENT_DEMO", "true")
    monkeypatch.setenv("LECTURER_AGENT_SESSION_COOKIE_SECURE", "false")
    monkeypatch.setenv("STUDENT_AGENT_DEMO_PASSWORD", PASSWORD)
    command.upgrade(Config("alembic.ini"), "head")
    seed_demo()


def test_demo_wire_context_prioritizes_student_across_fresh_and_followup_turns(tmp_path, monkeypatch):
    seed_workspace(tmp_path, monkeypatch)

    requests = []

    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        body = json.loads(await request.aread())
        latest, context, history = unpack_chat(body)
        requests.append((body, latest, context, history))
        # Scripted wire response only. The assertions below inspect the actual prompt.
        sources = context.get("sources", [])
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
            body, latest, context, history = requests[-1]
            assert body["model"] == "qwen3:4b" and latest == message
            assert [entry["role"] for entry in history] == ["user", "assistant"] * (len(history) // 2)
            return body, context, history, response.json()

        first = open_thread()
        prior = []
        for message in ("Hey, how are you?", "How many days in a year?", "What's your name?",
                        "What is Python?", "Teach me the basics.", "What is Python?"):
            wire, context, history, turn = send(first, message)
            assert not context
            assert turn["knowledge_basis"] == "general_knowledge"
            assert history == prior[-6:]
            assert wire["messages"][-1] == {"role": "user", "content": message + "\n/no_think"}
            assert "Personal Student Agent" in wire["messages"][0]["content"]
            assert "numbered" not in wire["messages"][0]["content"]
            prior.extend(({"role": "user", "content": message},
                          {"role": "assistant", "content": turn["reply"]["answer"]}))

        _, course, _, turn = send(first, "How does routing use destination prefixes?")
        assert course["sources"] and course["learning_signals"]
        assert turn["citations"]

        _, _, followup, _ = send(first, "Can you give me an example of that?")
        assert followup[-2]["content"] == "How does routing use destination prefixes?"
        assert followup[-1]["content"] == turn["reply"]["answer"]

        _, changed, history, _ = send(first, "Instead, can we discuss photosynthesis this time?")
        assert history and not changed

        _, fresh, history, _ = send(open_thread(), "talk like human")
        assert not history and not fresh


@pytest.mark.parametrize(("bad_answer", "done_reason", "eval_count", "error"), [
    ("Sure! Let's start with the basics of programming.", "stop", 91, "incomplete_answer"),
    ("A variable stores a value. Here is a simple example:", "stop", 30, "incomplete_answer"),
    ("Variables store values. Here’s a simple example to demonstrate how you can declare and use a variable in Python:",
     "stop", 51, "incomplete_answer"),
    ("Python is a versatile programming language. Here are some fundamental concepts to get you started:",
     "stop", 48, "incomplete_answer"),
    ("Create a file and write a small program. Here’s how you can do it:", "stop", 49, "incomplete_answer"),
    ("Variables store values. Try `x = 5` (integer), or `z =", "stop", 49, "incomplete_answer"),
    (":[{", "stop", 12, "incomplete_answer"),
    ("Try this:\n```python\nx = 3", "stop", 30, "incomplete_answer"),
    ("Okay, the user wants an introduction. I should answer briefly.", "stop", 32, "reasoning_output"),
    ("We need to respond to their prompt.", "stop", 44, "reasoning_output"),
    ("A variable stores a value.", "length", 550, "incomplete_answer"),
    ("A variable stores a value.", "stop", 550, "incomplete_answer"),
])
def test_student_retries_quality_failure_only_once(bad_answer, done_reason, eval_count, error):
    calls = []

    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        calls.append(json.loads(await request.aread()))
        return httpx.Response(200, json={"done": True, "done_reason": done_reason, "eval_count": eval_count,
                                       "message": {"role": "assistant", "content": json.dumps({
                                           "answer": bad_answer, "citation_ids": [], "insufficient_evidence": False,
                                           "limitations": [],
                                       })}})

    request = StudentPrompt(course_id="fictional", question="Teach me a new skill.", sources=(), history=())
    with pytest.raises(OllamaFailure) as failure:
        run(adapter(handler).respond, request)
    assert failure.value.code == error and len(calls) == 2
    assert calls[0]["messages"][-1] == calls[1]["messages"][-1]
    assert "Complete the explanation" in calls[1]["messages"][0]["content"]


@pytest.mark.parametrize(("index", "answer", "passes"), [
    (0, "Hey! I'm doing well.", True),
    (0, "Hello! Python is a programming language.", False),
    (1, "A common year has 365 days.", True),
    (2, "My name is [Your Name].", False),
    (2, "I'm Personal Student Agent.", True),
    (3, "Python is a programming language used to automate tasks.", True),
    (3, "Hey! How can I help you?", False),
    (4, "Sure! Let's start with the basics of Python programming.", False),
    (4, "In Python, variables store values such as x = 3. A function groups reusable instructions, "
        "and print(x) displays the stored number.", True),
    (5, "Python is a programming language.", True),
    (5, "The user wants to know. Python is a programming language.", False),
])
def test_live_diagnostic_distinguishes_usable_answers(index, answer, passes):
    assert check_answer(index, answer) is passes


def test_live_diagnostic_rejects_token_exhaustion_and_redacts_reasoning_in_content():
    base = {"done": True, "done_reason": "stop", "eval_count": 35,
            "message": {"role": "assistant", "content": "Python is a programming language."}}
    assert complete_response(final_message(base), 550)
    assert not complete_response(final_message(base | {"eval_count": 550}), 550)
    reasoning = base | {"message": {"role": "assistant", "content": "<think>internal</think>"}}
    result = final_message(reasoning)
    assert result["content"] is None and result["reasoning_in_content"]
    assert not complete_response(result, 550)


def test_student_model_override_keeps_lecturer_model_and_shared_inference_gate():
    settings = Settings(ai_provider="ollama", ollama_model="qwen3:4b", student_ollama_model="qwen2.5:3b")
    app = create_app(settings)
    lecturer = app.state.lecturer_provider
    student = app.state.student_provider.exchange
    assert lecturer.model == "qwen3:4b" and student.model == "qwen2.5:3b"
    assert lecturer._slot is student._slot


def test_student_model_override_rejects_untagged_model():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(student_ollama_model="qwen2.5")


@pytest.mark.parametrize(("rubric", "answer", "passes"), [
    (python_lesson, "We will cover variables, functions and loops. These topics will help you get started.", False),
    (python_lesson, "Variables store values. Functions are reusable blocks of code.", True),
    (python_lesson, "The print function outputs the message. The message is enclosed in single quotes.", True),
    (python_variable_example, "A variable stores a value. Here is a simple example:", False),
    (python_variable_example, "Example: `score =`", False),
    (python_variable_example, "A variable stores a value. Try `score = 3`.", True),
    (python_variable_example, "A variable stores a value.\n```python\nscore = 3\n```", True),
])
def test_compact_acceptance_requires_teaching_content(rubric, answer, passes):
    assert rubric(answer) is passes


@pytest.mark.parametrize("grounded", [False, True])
def test_qwen25_retries_unfinished_tutoring_as_text_only_without_sources(grounded):
    calls = []
    complete = "A variable stores a value, for example `score = 3`."

    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b", "size": 10}]})
        body = json.loads(await request.aread())
        calls.append(body)
        answer = "A variable stores a value. Here is an example:" if len(calls) == 1 else complete
        content = answer
        if "format" in body:
            content = json.dumps({"answer": answer, "citation_ids": ["S1"] if grounded else [],
                                  "insufficient_evidence": False, "limitations": []})
        return httpx.Response(200, json={"done": True, "done_reason": "stop",
                                       "message": {"role": "assistant", "content": content}})

    sources = (Evidence(id="topic:variables", title="Variables", excerpt=complete),) if grounded else ()
    request = StudentPrompt(course_id="fictional", question="Show a variable example.", sources=sources, history=())
    provider = OllamaStudentProvider(OllamaLecturerAgentProvider(
        Settings(ai_provider="ollama", ollama_model="qwen2.5:3b"), transport=httpx.MockTransport(handler),
    ))
    reply = run(provider.respond, request)
    assert len(calls) == 2 and "format" in calls[0]
    assert ("format" in calls[1]) is grounded
    assert reply.answer == complete
    assert reply.citation_ids == (("topic:variables",) if grounded else ())
    if not grounded:
        assert calls[0]["messages"] == calls[1]["messages"]
        assert reply.insufficient_evidence


LABEL_CASES = [
    # The first reply comes from a real qwen3:4b run.
    ("No, the mask for /28 is 255.255.255.240, not 255.255.255.28. The prefix length /28 means 28 bits of network, "
     "so the mask is 255.255.255.240 (from S2). Writing 255.255.255.28 is incorrect because the mask octets must be "
     "one of 0, 128, 192, 224, 240, 248, 252, 254, 255 (from S1).",
     "No, the mask for /28 is 255.255.255.240, not 255.255.255.28. The prefix length /28 means 28 bits of network, "
     "so the mask is 255.255.255.240. Writing 255.255.255.28 is incorrect because the mask octets must be "
     "one of 0, 128, 192, 224, 240, 248, 252, 254, 255."),
    ("Subtract the last octet from 256 [S1].", "Subtract the last octet from 256."),
    ("Subtract the last octet from 256 (sources: S1, S2) to get the block size.",
     "Subtract the last octet from 256 to get the block size."),
    ("According to S1, the block size is 32.", "The block size is 32."),
    ("The block size, as stated in S1 and S2, is 32.", "The block size is 32."),
    ("The block size is 32, as per S1.", "The block size is 32."),
    ("As per S2: the block size is 32.", "The block size is 32."),
    ("The block size is 32.\n\nSources: S1, S2", "The block size is 32."),
    ("- According to S1, use 224.\n- According to S2, use 240.", "- Use 224.\n- Use 240."),
    ("حجم الكتلة هو 32 (من S1).", "حجم الكتلة هو 32."),
    # Labels the backend never supplied are not hidden: the conversation service rejects them.
    ("The block size is 32 [S9].", "The block size is 32 [S9]."),
    # A bare label can be a device name, so it stays.
    ("Connect the host to S1 and test the link.", "Connect the host to S1 and test the link."),
]


def labelled_reply(answer, question="How do I find the block size?", excerpt="The block size is 256 minus the octet."):
    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        content = json.dumps({"answer": answer, "citation_ids": ["S1"], "insufficient_evidence": False,
                              "limitations": []}, ensure_ascii=False)
        return httpx.Response(200, json={"done": True, "done_reason": "stop",
                                       "message": {"role": "assistant", "content": content}})

    sources = (Evidence(id="material:one", title="Lesson", excerpt=excerpt),
               Evidence(id="material:two", title="Lesson", excerpt="A mask has contiguous one bits."))
    prompt = StudentPrompt(course_id="fictional", question=question, sources=sources, history=())
    provider = OllamaStudentProvider(OllamaLecturerAgentProvider(
        Settings(ai_provider="ollama", ollama_model="qwen3:4b"), transport=httpx.MockTransport(handler),
    ))
    return run(provider.respond, prompt)


@pytest.mark.parametrize(("answer", "shown"), LABEL_CASES)
def test_internal_source_labels_are_not_shown_in_the_answer(answer, shown):
    question = "ما حجم الكتلة؟" if "حجم" in answer else "How do I find the block size?"
    reply = labelled_reply(answer, question)
    assert reply.answer == shown
    assert reply.citation_ids == ("material:one",)


def test_a_label_that_is_a_real_name_in_the_course_stays():
    answer = "The frame leaves the access switch (S1) on port 2."
    assert labelled_reply(answer, question="Which port does switch S1 use?").answer == answer
    assert labelled_reply(answer, excerpt="Switch S1 connects the lab hosts.").answer == answer
    assert labelled_reply(answer).answer == "The frame leaves the access switch on port 2."


def test_a_bracketed_label_does_not_fail_the_student_message(tmp_path, monkeypatch):
    """The conversation service answers 503 to an inline citation, so a copied label used to block a good reply."""
    seed_workspace(tmp_path, monkeypatch)
    labels = iter(("[S1]", "[S99]"))

    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 10}]})
        reply = {"answer": f"Routers pick the longest matching prefix {next(labels)}.", "citation_ids": ["S1"],
                 "insufficient_evidence": False, "limitations": []}
        return httpx.Response(200, json={"done": True, "message": {"role": "assistant", "content": json.dumps(reply)}})

    with TestClient(create_app(Settings(), student_provider=adapter(handler))) as client:
        headers = login(client, DEMO_STUDENT_EMAIL)
        root = course_agent_path(DEMO_COURSE_ID) + "/conversations"
        path = f'{root}/{client.post(root, headers=headers, json={}).json()["id"]}/messages'

        def send():
            return client.post(path, headers=headers, json={
                "request_id": str(uuid4()), "message": "How does routing use destination prefixes?"})

        supplied = send()
        assert supplied.status_code == 200
        assert supplied.json()["reply"]["answer"] == "Routers pick the longest matching prefix."
        assert supplied.json()["citations"]
        # A label the backend never supplied is still an unverified citation.
        assert send().status_code == 503


@pytest.mark.parametrize("loop", ["(" + "see " * 1200, "The size" + " " * 4800 + "is 32", "according to " * 380])
def test_label_removal_stays_fast_when_the_model_repeats_itself(loop):
    started = perf_counter()
    assert hide_source_labels(loop, ["S1", "S2"], "") == loop.strip()
    assert perf_counter() - started < 1
