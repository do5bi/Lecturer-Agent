"""Module 2: scored practice answers become Module 3 verified attempts. Fictional data only."""

import ipaddress
from uuid import UUID, uuid4, uuid5

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.learning import MISCONCEPTION_CODES
from app.modules.ai_agent.models import Observation
from app.modules.student.practice import CHECK_BANK_ID, CHECK_ITEMS, QUIZ_2_ID, QUIZ_ID, QUIZZES
from app.seed_development import DEMO_COURSE_ID, OBJECTIVES, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)

MAYA, IDRIS = "maya.chen@example.test", "idris.rahman@example.test"
COURSE = f"/api/v1/student/courses/{DEMO_COURSE_ID}"


ALL_ITEMS = [(quiz_id, item) for quiz_id, (_, items) in QUIZZES.items() for item in items]
# The quizzes plus the check-only questions offered after a chat message.
BANK = ALL_ITEMS + [(CHECK_BANK_ID, item) for item in CHECK_ITEMS]


def test_every_question_maps_to_an_objective_and_every_wrong_option_to_a_known_code():
    assert len({f"{quiz_id}:{item.question.id}" for quiz_id, item in BANK}) == len(BANK)
    for _, item in BANK:
        assert item.objective in OBJECTIVES
        wrong = set(range(len(item.question.options))) - {item.correct}
        assert set(item.misconceptions) == wrong
        assert set(item.misconceptions.values()) <= MISCONCEPTION_CODES


def submit(client, headers, answers, attempt_id=None):
    attempt_id = attempt_id or str(uuid4())
    response = client.post(f"{COURSE}/practice/{QUIZ_ID}/attempts", headers=headers,
                           json={"attempt_id": attempt_id, "answers": answers})
    assert response.status_code == 200, response.text
    return attempt_id


def test_wrong_options_reach_module3_with_question_ids_and_codes(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email.in_([MAYA, IDRIS])).values(password_hash=test_hash))
        db.commit()
    wrong_network_and_hosts = {"network": 2, "broadcast": 3, "hosts": 0}
    with TestClient(create_app(settings)) as client:
        # Without an enabled agent the quiz still works and nothing is sent.
        headers = login(client, IDRIS)
        submit(client, headers, wrong_network_and_hosts)
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Observation)) == 0

        headers = login(client, MAYA)
        assert client.put(COURSE + "/agent", headers=headers).status_code == 200
        attempt_id = submit(client, headers, wrong_network_and_hosts)
        submit(client, headers, wrong_network_and_hosts, attempt_id)  # Idempotent retry.
    with Session(engine) as db:
        rows = {row.question_id: row for row in db.scalars(select(Observation))}
    assert set(rows) == {f"{QUIZ_ID}:network", f"{QUIZ_ID}:broadcast", f"{QUIZ_ID}:hosts"}
    network = rows[f"{QUIZ_ID}:network"]
    assert (network.outcome, network.misconception_code) == ("incorrect", "host_address_as_network")
    assert network.attempt_id == str(uuid5(UUID(attempt_id), "network"))
    assert network.activity_source == "practice" and network.source == "student_learning"
    assert (rows[f"{QUIZ_ID}:broadcast"].outcome, rows[f"{QUIZ_ID}:broadcast"].misconception_code) == ("correct", None)
    assert rows[f"{QUIZ_ID}:hosts"].misconception_code == "wrong_block_size"


def test_each_concept_has_at_least_four_different_questions():
    concepts = {"binary": OBJECTIVES[3], "ip": OBJECTIVES[4], "mask": OBJECTIVES[1], "subnet": OBJECTIVES[0]}
    for name, objective in concepts.items():
        questions = {f"{quiz_id}:{item.question.id}" for quiz_id, item in ALL_ITEMS if item.objective == objective}
        assert len(questions) >= 4, name


def rfc1918(address: str) -> bool:
    return any(ipaddress.ip_address(address) in ipaddress.ip_network(net)
               for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def valid_ipv4(text: str) -> bool:
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return False


def and_octets(address: str, mask: str) -> str:
    return str(ipaddress.IPv4Address(int(ipaddress.IPv4Address(address)) & int(ipaddress.IPv4Address(mask))))


# Each answer key is computed independently with the ipaddress module or plain arithmetic.
EXPECTED = {
    "network": str(ipaddress.ip_network("192.0.2.39/27", strict=False).network_address),
    "broadcast": str(ipaddress.ip_network("192.0.2.32/27").broadcast_address),
    "hosts": str(ipaddress.ip_network("192.0.2.32/27").num_addresses - 2),
    "binary-to-decimal": str(int("10110010", 2)),
    "decimal-to-binary": format(200, "08b"),
    "bitwise-and": and_octets("192.168.10.77", "255.255.255.240"),
    "all-but-two-bits": str(int("11111100", 2)),
    "private-range": lambda options: [o for o in options if rfc1918(o)],
    "network-portion": ".".join(str(ipaddress.ip_network("10.45.3.200/16", strict=False).network_address).split(".")[:2]),
    "valid-address": lambda options: [o for o in options if valid_ipv4(o)],
    "same-network": lambda options: [o for o in options
                                     if ipaddress.ip_address(o) in ipaddress.ip_network("192.0.2.10/24", strict=False)],
    "mask-27": str(ipaddress.ip_network("0.0.0.0/27").netmask),
    "prefix-for-50-hosts": "/" + str(max(p for p in range(1, 31) if 2 ** (32 - p) - 2 >= 50)),
    "mask-to-prefix": "/" + str(ipaddress.ip_network("0.0.0.0/255.255.248.0").prefixlen),
    "first-usable": str(next(ipaddress.ip_network("10.1.1.64/26").hosts())),
    "subnet-count": str(len(list(ipaddress.ip_network("192.0.2.0/24").subnets(new_prefix=28)))),
    "mask-26": str(ipaddress.ip_network("0.0.0.0/26").netmask),
    "mask-28": str(ipaddress.ip_network("0.0.0.0/28").netmask),
    "mask-29": str(ipaddress.ip_network("0.0.0.0/29").netmask),
    "mask-20": str(ipaddress.ip_network("0.0.0.0/20").netmask),
}


def test_every_answer_key_is_computed_correctly():
    assert {item.question.id for _, item in BANK} == set(EXPECTED)
    for _, item in BANK:
        options, expected = item.question.options, EXPECTED[item.question.id]
        if callable(expected):
            matches = expected(options)
            assert matches == [options[item.correct]], item.question.id  # Exactly one option qualifies.
        else:
            assert options[item.correct] == expected, item.question.id
            assert options.count(expected) == 1, item.question.id


def test_second_quiz_wrong_answer_reaches_module3(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email == MAYA).values(password_hash=test_hash))
        db.commit()
    _, items = QUIZZES[QUIZ_2_ID]
    answers = {item.question.id: item.correct for item in items} | {"binary-to-decimal": 0}  # 77: reversed bits
    with TestClient(create_app(settings)) as client:
        headers = login(client, MAYA)
        assert len(client.get(COURSE + "/practice").json()) == 3
        assert client.put(COURSE + "/agent", headers=headers).status_code == 200
        response = client.post(f"{COURSE}/practice/{QUIZ_2_ID}/attempts", headers=headers,
                               json={"attempt_id": str(uuid4()), "answers": answers})
        assert response.status_code == 200 and response.json()["score"] == len(items) - 1
    with Session(engine) as db:
        row = db.scalar(select(Observation).where(Observation.question_id == f"{QUIZ_2_ID}:binary-to-decimal"))
    assert (row.outcome, row.misconception_code, row.activity_source) == ("incorrect", "reversed_bit_order", "practice")


def test_check_only_mask_questions_use_other_prefixes_and_valid_wrong_masks():
    """Every wrong option is a different value, and none is the correct mask for that prefix."""
    for item in CHECK_ITEMS:
        prefix = int(item.question.id.split("-")[1])
        assert prefix != 27 and f"/{prefix} prefix" in item.question.prompt
        options = item.question.options
        assert len(set(options)) == len(options)
        correct = str(ipaddress.ip_network(f"0.0.0.0/{prefix}").netmask)
        assert [o for o in options if o == correct] == [options[item.correct]]
