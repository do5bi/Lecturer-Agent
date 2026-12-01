"""Opt-in live verification using only the installed local model and fictional records."""

import argparse
import json
import os
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import monotonic
from pathlib import Path
import re

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.core.config import REPOSITORY_ROOT, Settings
from app.core.database import build_engine
from app.main import create_app
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed
from sqlalchemy.orm import Session


QUESTIONS = (
    ("english", "Explain the main learning objectives of Week 6 and suggest three teaching activities to help students understand them."),
    ("arabic", "اشرح لي الفرق بين Network Address و Broadcast Address باستخدام مثال 192.168.1.0/24."),
    ("mixed", "اشرح Subnet Mask بطريقة بسيطة، وأعطني مثال عملي على /24."),
    ("course", "What does Week 6 Routing cover in NET302? Base the answer on the weekly topic."),
    ("follow_up", "How could I demonstrate that topic in class? Keep the recommendation concrete."),
)


def review(label, outcome):
    answer = outcome["message"]
    if outcome["mode"] != "model":
        return False
    arabic = bool(re.search(r"[\u0621-\u064a]", answer))
    if label == "arabic":
        return arabic and not outcome["cited_ids"] and all(ip in answer for ip in ["192.168.1.0", "192.168.1.255"])
    if label == "mixed":
        return arabic and not outcome["cited_ids"] and "/24" in answer and "255.255.255.0" in answer
    if label in {"course", "english"}:
        return (not arabic and any("Week 6" in e["title"] and e["id"] in outcome["cited_ids"] for e in outcome["evidence"]))
    return (any(word in answer.casefold() for word in ("route", "routing", "prefix", "packet"))
            and any("Week 6" in e["title"] and e["id"] in outcome["cited_ids"] for e in outcome["evidence"]))



def verify_recommendation(client, headers):
    root = f"/api/v1/courses/{DEMO_COURSE_ID}/recommendations"
    response = client.post(root + "/refresh", headers=headers)
    response.raise_for_status()
    selected = next(item for item in response.json()["recommendations"] if item["rule_id"] == "strategy.objective_activity")
    path = f"{root}/{selected['id']}"
    start = monotonic()
    response = client.post(path + "/analysis", headers=headers)
    elapsed = round(monotonic() - start, 2)
    response.raise_for_status()
    answer = response.json()["result"]
    current = client.get(path).json()
    allowed = {source["id"] for source in selected["evidence"]}
    citations = set(answer["cited_ids"])
    passed = (answer["mode"] == "model" and bool(citations & allowed)
              and current["status"] == selected["status"] and current["revision"] == selected["revision"]
              and bool(current["analysis"])
              and any(word in answer["message"].casefold() for word in ("network", "address", "design", "routing", "ipv4")))
    cached = client.post(path + "/analysis", headers=headers) if passed else None
    passed = passed and cached.is_success and cached.json()["reused"]
    print(json.dumps({"case": "recommendation", "passed": passed, "rule": selected["rule_id"],
                      "mode": answer["mode"], "answer": answer["message"], "cited": len(citations),
                      "seconds": elapsed, "failure": answer["failure_code"],
                      "review_unchanged": current["revision"] == selected["revision"]}, ensure_ascii=False), flush=True)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=[entry[0] for entry in QUESTIONS])
    parser.add_argument("--recommendation", action="store_true", help="Verify the real recommendation analysis endpoint instead.")
    options = parser.parse_args()
    selected = options.case
    cases = [entry for entry in QUESTIONS if not selected or entry[0] in selected]
    if selected and "follow_up" in selected and "course" not in selected:
        parser.error("Select the course case before follow_up.")
    local = REPOSITORY_ROOT / ".local"
    local.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="ollama-live-", dir=local) as scratch:
        data = Path(scratch)
        password = token_urlsafe(32)
        os.environ.update({
            "LECTURER_AGENT_DATABASE_URL": f"sqlite:///{(data / 'db.sqlite3').as_posix()}",
            "LECTURER_AGENT_MATERIAL_STORAGE_DIR": str(data / "materials"),
            "LECTURER_AGENT_DEV_PASSWORD": password,
            "LECTURER_AGENT_AI_PROVIDER": "ollama",
            "LECTURER_AGENT_SESSION_COOKIE_SECURE": "false",
        })
        config = Config("alembic.ini")
        command.upgrade(config, "head")
        settings = Settings(ollama_model="qwen3:4b")
        engine = build_engine(settings.database_url)
        try:
            with Session(engine) as db:
                seed(db)
        finally:
            engine.dispose()
        with TestClient(create_app(settings)) as client:
            login = client.post("/api/v1/auth/login", headers={"X-Lecturer-Request": "1"},
                                json={"email": DEV_EMAIL, "password": password})
            login.raise_for_status()
            headers = {"X-CSRF-Token": login.json()["csrf_token"]}
            root = f"/api/v1/lecturer-agent/courses/{DEMO_COURSE_ID}"
            readiness = client.get(root + "/status")
            readiness.raise_for_status()
            status = readiness.json()
            print(json.dumps({"readiness": status}, ensure_ascii=False), flush=True)
            if status["state"] != "ready":
                return 1
            if options.recommendation:
                return 0 if verify_recommendation(client, headers) else 1
            thread = client.post(root + "/conversations", headers=headers, json={"title": "Fictional live verification"})
            thread.raise_for_status()
            path = root + "/conversations/" + thread.json()["id"]
            results = []
            for label, question in cases:
                start = monotonic()
                turn = client.post(path + "/messages", headers=headers, json={"question": question})
                if turn.status_code != 201:
                    result = {"case": label, "passed": False, "status": turn.status_code}
                else:
                    outcome = turn.json()["answer"]
                    result = {"case": label, "passed": review(label, outcome), "mode": outcome["mode"],
                              "answer": outcome["message"], "cited": len(outcome["cited_ids"]),
                              "failure": outcome["failure_code"], "seconds": round(monotonic() - start, 2)}
                results.append(result)
                print(json.dumps(result, ensure_ascii=False), flush=True)
            history = client.get(path)
            history.raise_for_status()
            persisted = len(history.json()["turns"]) == len(cases)
            print(json.dumps({"persisted_all_turns": persisted}), flush=True)
            return 0 if persisted and all(item["passed"] for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
