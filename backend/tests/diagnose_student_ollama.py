"""Opt-in comparison of real Ollama chat and the Student Agent API on fictional data."""

import argparse
import ast
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from anyio import run
from fastapi.testclient import TestClient

from app.core.config import REPOSITORY_ROOT, Settings
from app.integrations.ollama import (
    NUM_PREDICT, OllamaFailure, OllamaLecturerAgentProvider, introduction_only, nonthinking_message, reasoning_like,
)
from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.contracts import ActivityContext, DEMO_COURSE_ID, DEMO_STUDENT_EMAIL, StudentAgentContracts
from app.modules.lecturer.policy_schemas import Activity
from live_student_ollama import GROUNDED_QUESTION, ROOT, Conversation, seed_demo


QUESTIONS = (
    "Hey, how are you?",
    "How many days in a year?",
    "What's your name?",
    "What is Python?",
    "Teach me the basics.",
    "What is Python?",
)


class RecordingExchange(OllamaLecturerAgentProvider):
    """Capture the final payload at the HTTP boundary, including retry attempts."""

    def __init__(self, settings):
        super().__init__(settings)
        self.calls = []

    async def json_request(self, client, method, path, payload=None):
        if path != "/api/chat":
            return await super().json_request(client, method, path, payload)
        record = {"request": deepcopy(payload)}
        self.calls.append(record)
        started = monotonic()
        try:
            response = await super().json_request(client, method, path, payload)
            record["response"] = final_message(response)
            return response
        except OllamaFailure as exc:
            record["failure"] = exc.code
            raise
        finally:
            record["seconds"] = round(monotonic() - started, 3)


def final_message(data):
    message = data.get("message")
    if not isinstance(message, dict):
        message = {}
    content = message.get("content")
    reasoning_in_content = isinstance(content, str) and reasoning_like(content)
    if isinstance(content, str) and content.lstrip().startswith("{"):
        try:
            structured = json.loads(content)
            answer = structured.get("answer") if isinstance(structured, dict) else None
            reasoning_in_content |= isinstance(answer, str) and reasoning_like(answer)
        except ValueError:
            pass
    return {"role": message.get("role"), "content": None if reasoning_in_content else content,
            "reasoning_in_content": reasoning_in_content,
            "thinking_present": bool(message.get("thinking")), "done": data.get("done"),
            "done_reason": data.get("done_reason"), "prompt_eval_count": data.get("prompt_eval_count"),
            "eval_count": data.get("eval_count")}


async def query(exchange, method, path, payload=None):
    async with exchange.client() as client:
        return await exchange.json_request(client, method, path, payload)


def run_chat(exchange, payload):
    started = monotonic()
    try:
        result = run(query, exchange, "POST", "/api/chat", payload)
        return final_message(result) | {"seconds": round(monotonic() - started, 3)}
    except OllamaFailure as exc:
        return {"failure": exc.code, "seconds": round(monotonic() - started, 3)}


def check_answer(index, text):
    """Fictional transcript rubric, independent of the tutor's response generation."""
    if not isinstance(text, str) or not text.strip() or reasoning_like(text) or introduction_only(text):
        return False
    folded = text.casefold()
    if index == 0:
        return not any(word in folded for word in ("routing prefix", "python is", "365 days"))
    if index == 1:
        return bool(re.search(r"\b365\b", folded))
    if index == 2:
        return "personal student agent" in folded and "[your name]" not in folded
    if index in {3, 5}:
        return "python" in folded and any(word in folded for word in ("programming language", "scripting language"))
    concepts = re.findall(r"\b(?:variables?|strings?|numbers?|integers?|functions?|loops?|lists?|conditions?)\b", folded)
    example = bool(re.search(r"\bprint\s*\(|\b\w+\s*=\s*\S|\b(?:for|if) [^\n]+:", folded))
    return (("python" in folded or example) and len(folded.split()) >= 18
            and (len(set(concepts)) >= 2 or (bool(concepts) and example)))


def python_lesson(answer):
    """Require explanations of two concepts, not just names in a lesson outline."""
    explanations = (
        r"\bvariables?\b[^.!?\n]{0,75}\b(?:stores?|holds?|assign\w*|names?|represents?)\b",
        r"\bfunctions?\b[^.!?\n]{0,75}\b(?:performs?|reus\w*|blocks?|returns?|calls?|tasks?|outputs?|displays?)\b",
        r"\b(?:loops?|iteration)\b[^.!?\n]{0,75}\b(?:repeats?|iterat\w*|foreach|sequence)\b",
        r"\b(?:strings?|text|message)\b[^.!?\n]{0,75}\b(?:characters?|quotes?|data type)\b",
    )
    return sum(bool(re.search(pattern, answer, re.I)) for pattern in explanations) >= 2


def python_variable_example(answer):
    """Require an actual Python assignment in the example, including inline examples."""
    for candidate in re.split(r"[`\n]", answer):
        try:
            statements = ast.parse(candidate.strip()).body
        except SyntaxError:
            continue
        if any(isinstance(statement, (ast.Assign, ast.AnnAssign)) and statement.value is not None
               for statement in statements):
            return True
    return False


def complete_response(response, limit=None):
    tokens = response.get("eval_count")
    return (response.get("done") is True and response.get("role") == "assistant"
            and response.get("done_reason") in {None, "stop"} and not response.get("reasoning_in_content")
            and not (limit is not None and type(tokens) is int and tokens >= limit))


def wire_answer(call):
    content = call.get("response", {}).get("content")
    if not isinstance(content, str) or "format" not in call["request"]:
        return content
    try:
        decoded = json.loads(content)
    except ValueError:
        return None
    return decoded.get("answer") if isinstance(decoded, dict) else None


def trace_case(report, lane, index, answer, **details):
    passed = check_answer(index, answer)
    report[lane].append({"turn": index + 1, "question": QUESTIONS[index], "answer": answer,
                         "answer_check": passed, **details})
    return passed


def direct_chat(exchange, report):
    history = []
    checks = []
    for index, question in enumerate(QUESTIONS):
        messages = [{"role": "system", "content": "You are Personal Student Agent."}, *history[-6:],
                    {"role": "user", "content": nonthinking_message(question, exchange.model)}]
        payload = {"model": exchange.model, "messages": messages, "stream": False, "think": False,
                   "options": {"temperature": 0, "num_ctx": 6144, "num_predict": NUM_PREDICT, "num_thread": exchange.threads},
                   "keep_alive": exchange.keep_alive}
        response = run_chat(exchange, payload)
        answer = response.get("content")
        complete = complete_response(response, NUM_PREDICT)
        checks.append(trace_case(report, "direct", index, answer, request=payload, response=response,
                                 complete=complete) and complete)
        if complete and isinstance(answer, str) and answer:
            history.extend(({"role": "user", "content": question}, {"role": "assistant", "content": answer}))
    return all(checks)


def application_chat(exchange, settings, password, report, replay):
    checks = []
    expected_history = []
    with TestClient(create_app(settings, lecturer_provider=exchange), raise_server_exceptions=False) as client:
        conversation = Conversation.open(client, password)
        seen_turns = set()
        for index, question in enumerate(QUESTIONS):
            exchange.calls.clear()
            request_id = str(uuid4())
            response = conversation.send(question, request_id=request_id)
            saved = response.json() if response.status_code == 200 else {}
            answer = (saved.get("reply") or {}).get("answer")
            calls = list(exchange.calls)
            messages = calls[0]["request"]["messages"] if calls else []
            bounded_history = [{"role": turn["role"], "content": turn["content"][:500 if turn["role"] == "user" else 700]}
                               for turn in expected_history[-6:]]
            wire_correct = bool(messages and messages[0]["role"] == "system"
                                and messages[-1] == {"role": "user", "content": nonthinking_message(question, exchange.model)}
                                and messages[1:-1] == bounded_history)
            new_turn = saved.get("id") is not None and saved["id"] not in seen_turns and saved.get("question") == question
            if new_turn:
                seen_turns.add(saved["id"])
                expected_history.extend(({"role": "user", "content": question},
                                         {"role": "assistant", "content": answer}))
            cached = conversation.send(question, request_id=request_id) if new_turn else None
            replay_correct = bool(cached is not None and cached.status_code == 200 and cached.json() == saved
                                  and len(exchange.calls) == len(calls))
            wire_response = calls[-1].get("response", {}) if calls else {}
            complete = complete_response(wire_response, NUM_PREDICT)
            parsed_answer = wire_answer(calls[-1]) if calls else None
            parse_matches = isinstance(parsed_answer, str) and parsed_answer.strip() == answer
            replay_result, without_schema = None, None
            if replay and calls:
                original = calls[-1]["request"]
                replay_result = run_chat(exchange, original)
                without_schema = run_chat(exchange, {key: value for key, value in original.items() if key != "format"})
            checks.append(trace_case(report, "application", index, answer, request_id=request_id,
                                     turn_id=saved.get("id"), http_status=response.status_code, ollama_calls=calls,
                                     wire_correct=wire_correct, new_turn=new_turn, replay_correct=replay_correct,
                                     parsed_answer_matches=parse_matches, complete=complete, direct_exact_replay=replay_result,
                                     direct_without_schema=without_schema)
                          and wire_correct and new_turn and replay_correct and parse_matches and complete)

        readback = client.get(conversation.path)
        report["persisted_turns_match"] = (
            readback.status_code == 200
            and [(turn["question"], (turn["reply"] or {}).get("answer")) for turn in reversed(readback.json()["items"])]
            == [(expected_history[i]["content"], expected_history[i + 1]["content"])
                for i in range(0, len(expected_history), 2)]
            and len(seen_turns) == len(QUESTIONS)
        )
    return all(checks) and report["persisted_turns_match"]


def thinking_probe(exchange):
    """Hold the task and sampling fixed while changing only the thinking control."""
    question = QUESTIONS[3]
    identity = "You are Personal Student Agent. Answer directly."
    settings = {"model": exchange.model, "stream": False, "think": False, "keep_alive": exchange.keep_alive,
                "options": {"temperature": 0, "num_ctx": 6144, "num_predict": NUM_PREDICT,
                            "num_thread": exchange.threads}}
    results = {}
    for name, latest in (("native_think_false", question),
                         ("native_soft_switch", nonthinking_message(question, exchange.model))):
        payload = settings | {"messages": [{"role": "system", "content": identity},
                                          {"role": "user", "content": latest}]}
        results[name] = {"request": payload, "response": run_chat(exchange, payload)}

    # Match the official Qwen3 tokenizer's enable_thinking=False generation prefix
    # for a basic text chat. This bypasses the installed Ollama chat template.
    raw = (f"<|im_start|>system\n{identity}<|im_end|>\n<|im_start|>user\n{question}<|im_end|>\n"
           "<|im_start|>assistant\n<think>\n\n</think>\n\n")
    payload = settings | {"raw": True, "prompt": raw,
                          "options": settings["options"] | {"stop": ["<|im_end|>", "<|im_start|>"]}}
    try:
        response = run(query, exchange, "POST", "/api/generate", payload)
        content = response.get("response")
        response = final_message(response | {"message": {"role": "assistant", "content": content,
                                                          "thinking": response.get("thinking")}})
    except OllamaFailure as exc:
        response = {"failure": exc.code}
    results["raw_empty_think_prefill"] = {"request": payload, "response": response}

    for result in results.values():
        reply = result["response"]
        result["answer_check"] = complete_response(reply, NUM_PREDICT) and check_answer(3, reply.get("content"))
        result["nonthinking_observed"] = result["answer_check"] and not reply.get("thinking_present")
    return results


def compact_acceptance(exchange, settings, password, report):
    """Run seven real tutoring turns and a protected-activity denial in one demo."""
    protected_id = str(uuid4())

    def resolve(db, enrollment, context_id):
        user = db.get(User, enrollment.student_id)
        if enrollment.course_id != DEMO_COURSE_ID or user is None or user.email != DEMO_STUDENT_EMAIL:
            return None
        if context_id == protected_id:
            return ActivityContext(Activity.OFFICIAL_QUIZZES, "acceptance")
        if context_id is None:
            return ActivityContext(Activity.LECTURE_REVISION, "acceptance")
        return None

    questions = (
        ("greeting", QUESTIONS[0], lambda answer: check_answer(0, answer)),
        ("general", QUESTIONS[1], lambda answer: check_answer(1, answer)),
        ("identity", QUESTIONS[2], lambda answer: check_answer(2, answer)),
        ("python_context", QUESTIONS[3], lambda answer: check_answer(3, answer)),
        ("teaching", QUESTIONS[4], python_lesson),
        ("requested_code_example", "Explain variables in Python with a simple code example.", python_variable_example),
        ("grounded_citation", GROUNDED_QUESTION, None),
    )
    cases = []
    app = create_app(settings, lecturer_provider=exchange, student_contracts=StudentAgentContracts(resolve_activity=resolve))
    with TestClient(app, raise_server_exceptions=False) as client:
        thread = Conversation.open(client, password)
        for name, question, rubric in questions:
            exchange.calls.clear()
            result = thread.send(question)
            turn = result.json() if result.status_code == 200 else {}
            answer = (turn.get("reply") or {}).get("answer")
            wire = exchange.calls[-1] if exchange.calls else {}
            response = wire.get("response", {})
            latest = wire["request"]["messages"][-1] if wire else {}
            valid = (isinstance(answer, str) and complete_response(response, NUM_PREDICT)
                     and latest.get("role") == "user"
                     and latest.get("content", "").endswith(nonthinking_message(question, exchange.model)))
            if valid:
                valid = rubric(answer) if rubric else thread.grounded(result)
            if valid and name == "teaching":
                messages = wire["request"]["messages"]
                valid = (len(messages) >= 4 and messages[-3]["content"] == QUESTIONS[3]
                         and messages[-2]["role"] == "assistant")
            parsed_answer = wire_answer(wire) if wire else None
            if isinstance(answer, str):
                valid = valid and isinstance(parsed_answer, str) and parsed_answer.strip() == answer
            cases.append({"case": name, "pass": bool(valid), "status": result.status_code, "answer": answer,
                          "ollama_answer": parsed_answer, "seconds": wire.get("seconds"),
                          "thinking_present": response.get("thinking_present"), "done_reason": response.get("done_reason")})
            print(f"{name}: {'pass' if valid else 'fail'} (HTTP {result.status_code})", flush=True)
        exchange.calls.clear()
        protected = client.post(ROOT + "/conversations", headers=thread.headers, json={"context_id": protected_id})
        valid = protected.status_code == 403 and not exchange.calls
        cases.append({"case": "protected_assessment", "pass": valid, "status": protected.status_code,
                      "provider_calls": len(exchange.calls)})
        print(f"protected_assessment: {'pass' if valid else 'fail'} (HTTP {protected.status_code})", flush=True)
    report["acceptance"] = cases
    return all(case["pass"] for case in cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="Also replay each application request directly with and without the output schema.")
    parser.add_argument("--thinking-probe", action="store_true", help="Compare native and template-bypassed non-thinking modes.")
    parser.add_argument("--acceptance", action="store_true", help="Run the compact release suite against the configured model.")
    options = parser.parse_args()
    local = REPOSITORY_ROOT / ".local"
    local.mkdir(exist_ok=True)
    output = local / f"student-ollama-diagnostic-{uuid4().hex[:10]}.json"
    report = {"direct": [], "application": []}
    try:
        with TemporaryDirectory(prefix="student-diagnostic-", dir=local) as scratch:
            password = token_urlsafe(32)
            settings = seed_demo(Path(scratch), password)
            exchange = RecordingExchange(settings)
            report["model"] = exchange.model
            report["readiness"] = run(exchange.status).state
            if report["readiness"] == "ready":
                report["ollama_version"] = run(query, exchange, "GET", "/api/version").get("version")
                info = run(query, exchange, "POST", "/api/show", {"model": exchange.model})
                template = info.get("template")
                report["model_template"] = template
                report["template_sha256"] = sha256(template.encode()).hexdigest() if isinstance(template, str) else None
                report["model_parameters"] = info.get("parameters")
                report["model_capabilities"] = info.get("capabilities")
                report["model_thinking_controls"] = info.get("thinking")
                if options.thinking_probe:
                    report["thinking_probe"] = thinking_probe(exchange)
                if options.acceptance:
                    report["acceptance_pass"] = compact_acceptance(exchange, settings, password, report)
                else:
                    report["direct_pass"] = direct_chat(exchange, report)
                    report["application_pass"] = application_chat(exchange, settings, password, report, options.replay)
    except OllamaFailure as exc:
        report["failure"] = exc.code
    except (Exception, KeyboardInterrupt) as exc:
        report["failure"] = type(exc).__name__
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Fictional diagnostic report: {output}")
    print(f"Model readiness: {report.get('readiness', 'unknown')}")
    if options.acceptance:
        print(f"Compact acceptance: {report.get('acceptance_pass', 'not run')}")
        return 0 if report.get("acceptance_pass") else 1
    print(f"Direct chat: {report.get('direct_pass', 'not run')}; application API: {report.get('application_pass', 'not run')}")
    return 0 if report.get("direct_pass") and report.get("application_pass") else 1


if __name__ == "__main__":
    raise SystemExit(main())
