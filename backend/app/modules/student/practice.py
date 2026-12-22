"""Fictional, server-scored practice catalog for the existing development course."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai_agent.learning import VerifiedAttempt, record_verified_attempt
from app.modules.lecturer.course_models import LearningObjective
from app.modules.student.schemas import Question, Quiz
from app.seed_development import DEMO_COURSE_ID, OBJECTIVES


QUIZ_ID = "0cd663fa-d586-421a-96cb-40cf67b55df1"


@dataclass(frozen=True)
class Item:
    question: Question
    correct: int
    explanation: str
    # Text of the NET302 learning objective this question checks. IDs differ per database.
    objective: str = ""
    # Wrong option index -> code from Module 3's MISCONCEPTION_CODES.
    misconceptions: dict[int, str] = field(default_factory=dict)


ITEMS = (
    Item(Question(id="network", prompt="Which address identifies the network containing 192.0.2.39/27?",
                  options=("192.0.2.0", "192.0.2.32", "192.0.2.39", "192.0.2.63")), 1,
         "A /27 has blocks of 32 addresses. The block containing .39 starts at .32.",
         objective=OBJECTIVES[0],
         misconceptions={0: "wrong_block_size", 2: "host_address_as_network", 3: "broadcast_as_network"}),
    Item(Question(id="broadcast", prompt="What is the broadcast address for 192.0.2.32/27?",
                  options=("192.0.2.32", "192.0.2.33", "192.0.2.62", "192.0.2.63")), 3,
         "The next block starts at .64. Its preceding address, .63, has every host bit set.",
         objective=OBJECTIVES[0],
         misconceptions={0: "network_as_broadcast", 1: "host_address_as_broadcast", 2: "host_address_as_broadcast"}),
    Item(Question(id="hosts", prompt="How many usable host addresses are in a traditional IPv4 /27 subnet?",
                  options=("16", "27", "30", "32")), 2,
         "Five host bits give 32 addresses. In this subnet the network and broadcast addresses are reserved.",
         objective=OBJECTIVES[1],
         misconceptions={0: "wrong_block_size", 1: "prefix_as_host_count", 3: "counts_reserved_addresses"}),
)


BINARY, ADDRESSING = OBJECTIVES[3], OBJECTIVES[4]
SUBNETS, PREFIXES = OBJECTIVES[0], OBJECTIVES[1]

QUIZ_2_ID = "e99c37d9-360c-49a8-a5cd-3dac38e6ad94"
QUIZ_2_ITEMS = (
    Item(Question(id="binary-to-decimal", prompt="What is the decimal value of the octet 10110010?",
                  options=("77", "146", "178", "182")), 2,
         "128 + 32 + 16 + 2 = 178.", objective=BINARY,
         misconceptions={0: "reversed_bit_order", 1: "binary_place_value", 3: "binary_place_value"}),
    Item(Question(id="decimal-to-binary", prompt="Which binary octet equals 200?",
                  options=("11001000", "00010011", "11000100", "11010000")), 0,
         "200 = 128 + 64 + 8, so bits 128, 64 and 8 are set.", objective=BINARY,
         misconceptions={1: "reversed_bit_order", 2: "binary_place_value", 3: "binary_place_value"}),
    Item(Question(id="bitwise-and", prompt="What is the bitwise AND of 192.168.10.77 and 255.255.255.240?",
                  options=("192.168.10.64", "192.168.10.253", "192.168.10.240", "192.168.10.77")), 0,
         "77 is 01001101 and 240 is 11110000. Keeping only the bits set in both gives 01000000, which is 64.",
         objective=BINARY,
         misconceptions={1: "and_as_or", 2: "mask_as_result", 3: "host_address_as_network"}),
    Item(Question(id="all-but-two-bits", prompt="What is the decimal value of the octet 11111100?",
                  options=("252", "63", "254", "248")), 0,
         "255 - 2 - 1 = 252.", objective=BINARY,
         misconceptions={1: "reversed_bit_order", 2: "binary_place_value", 3: "binary_place_value"}),
    Item(Question(id="private-range", prompt="Which address is in an RFC 1918 private range?",
                  options=("172.20.4.9", "172.32.4.9", "192.169.1.1", "11.0.0.1")), 0,
         "172.16.0.0/12 covers 172.16.0.0 to 172.31.255.255.", objective=ADDRESSING,
         misconceptions={1: "private_range_confusion", 2: "private_range_confusion", 3: "private_range_confusion"}),
    Item(Question(id="network-portion", prompt="In 10.45.3.200/16, which octets form the network portion?",
                  options=("10.45", "10", "10.45.3", "3.200")), 0,
         "A /16 prefix covers the first two octets.", objective=ADDRESSING,
         misconceptions={1: "classful_assumption", 2: "prefix_split_error", 3: "prefix_split_error"}),
    Item(Question(id="valid-address", prompt="Which of these is a valid IPv4 host address?",
                  options=("192.168.1.300", "192.168.1.30", "192.168.1", "192.168.1.30.1")), 1,
         "An IPv4 address has exactly four octets, each from 0 to 255.", objective=ADDRESSING,
         misconceptions={0: "octet_out_of_range", 2: "octet_count_error", 3: "octet_count_error"}),
    Item(Question(id="same-network", prompt="Which address is on the same /24 network as 192.0.2.10?",
                  options=("192.0.2.200", "192.0.3.10", "192.1.2.10", "193.0.2.10")), 0,
         "A /24 shares the first three octets: 192.0.2.", objective=ADDRESSING,
         misconceptions={1: "prefix_split_error", 2: "prefix_split_error", 3: "prefix_split_error"}),
)

QUIZ_3_ID = "0b2af2d0-d4d9-4839-a5ed-e820f329fbcf"
QUIZ_3_ITEMS = (
    Item(Question(id="mask-27", prompt="What is the dotted-decimal subnet mask for a /27 prefix?",
                  options=("255.255.255.224", "255.255.255.27", "255.255.255.240", "255.255.255.192")), 0,
         "27 network bits leave 3 network bits in the last octet: 128 + 64 + 32 = 224.", objective=PREFIXES,
         misconceptions={1: "prefix_to_mask_conversion", 2: "prefix_to_mask_conversion", 3: "prefix_to_mask_conversion"}),
    Item(Question(id="prefix-for-50-hosts", prompt="What is the longest prefix that still gives 50 usable host addresses?",
                  options=("/26", "/27", "/25", "/50")), 0,
         "A /26 gives 64 addresses, 62 of them usable. A /27 gives only 30.", objective=PREFIXES,
         misconceptions={1: "counts_reserved_addresses", 2: "wrong_block_size", 3: "prefix_as_host_count"}),
    Item(Question(id="mask-to-prefix", prompt="Which prefix length matches the mask 255.255.248.0?",
                  options=("/21", "/22", "/20", "/24")), 0,
         "248 is 11111000, so 16 + 5 = 21 network bits.", objective=PREFIXES,
         misconceptions={1: "prefix_to_mask_conversion", 2: "prefix_to_mask_conversion", 3: "classful_assumption"}),
    Item(Question(id="first-usable", prompt="What is the first usable host address in 10.1.1.64/26?",
                  options=("10.1.1.65", "10.1.1.64", "10.1.1.1", "10.1.1.127")), 0,
         "The network address .64 is reserved, so the first usable host is .65.", objective=SUBNETS,
         misconceptions={1: "counts_reserved_addresses", 2: "wrong_block_size", 3: "counts_reserved_addresses"}),
    Item(Question(id="subnet-count", prompt="How many /28 subnets fit in one /24 network?",
                  options=("16", "14", "28", "4")), 0,
         "Borrowing 4 bits gives 2^4 = 16 subnets.", objective=SUBNETS,
         misconceptions={1: "counts_reserved_addresses", 2: "prefix_as_host_count", 3: "wrong_block_size"}),
)

QUIZZES = {
    QUIZ_ID: ("Subnetting fundamentals", ITEMS),
    QUIZ_2_ID: ("Binary numbers and IPv4 addressing", QUIZ_2_ITEMS),
    QUIZ_3_ID: ("Subnet masks and subnets", QUIZ_3_ITEMS),
}

# Extra questions used only as chat check questions, never shown as a quiz. They give the
# check question a different prefix from the one the chat just discussed.
CHECK_BANK_ID = "ed0a7812-4608-4202-b51d-48ce7ac759eb"
MASK_WRONG = {1: "prefix_to_mask_conversion", 2: "prefix_to_mask_conversion", 3: "prefix_to_mask_conversion"}
CHECK_ITEMS = (
    Item(Question(id="mask-26", prompt="What is the dotted-decimal subnet mask for a /26 prefix?",
                  options=("255.255.255.192", "255.255.255.26", "255.255.255.224", "255.255.255.128")), 0,
         "26 network bits leave 2 network bits in the last octet: 128 + 64 = 192.", objective=PREFIXES,
         misconceptions=MASK_WRONG),
    Item(Question(id="mask-28", prompt="What is the dotted-decimal subnet mask for a /28 prefix?",
                  options=("255.255.255.240", "255.255.255.28", "255.255.255.248", "255.255.255.224")), 0,
         "28 network bits leave 4 network bits in the last octet: 128 + 64 + 32 + 16 = 240.", objective=PREFIXES,
         misconceptions=MASK_WRONG),
    Item(Question(id="mask-29", prompt="What is the dotted-decimal subnet mask for a /29 prefix?",
                  options=("255.255.255.248", "255.255.255.29", "255.255.255.252", "255.255.255.240")), 0,
         "29 network bits leave 5 network bits in the last octet: 128 + 64 + 32 + 16 + 8 = 248.", objective=PREFIXES,
         misconceptions=MASK_WRONG),
    Item(Question(id="mask-20", prompt="What is the dotted-decimal subnet mask for a /20 prefix?",
                  options=("255.255.240.0", "255.255.255.240", "255.255.255.20", "255.255.248.0")), 0,
         "16 bits fill the first two octets. The other 4 go in the third octet: 128 + 64 + 32 + 16 = 240.",
         objective=PREFIXES, misconceptions=MASK_WRONG),
)


def items_for(quiz_id: str) -> tuple[Item, ...] | None:
    entry = QUIZZES.get(quiz_id)
    return entry[1] if entry else None


def catalog(course_id: str) -> list[Quiz]:
    if course_id != DEMO_COURSE_ID:
        return []
    return [Quiz(id=quiz_id, title=title,
                 instructions="Choose one answer for each question. Review the explanations after submitting.",
                 questions=[item.question for item in items])
            for quiz_id, (title, items) in QUIZZES.items()]


AGENT_NOT_ENABLED = "Provision the student agent first."


def record_evidence(db: Session, student_id: str, course_id: str, attempt_id: str, submitted_at: datetime,
                    answers: dict[str, int], quiz_id: str = QUIZ_ID, items: tuple[Item, ...] = ITEMS) -> int:
    """Send each scored question to Module 3 inside the caller's transaction. Returns the number recorded.

    Nothing is sent when the student has not enabled the personal agent. Module 3 also skips
    students who turned memory off, and applies their analytics sharing choice.
    """
    texts = {item.objective for item in items if item.objective}
    objectives = dict(db.execute(select(LearningObjective.text, LearningObjective.id).where(
        LearningObjective.course_id == course_id, LearningObjective.archived_at.is_(None),
        LearningObjective.text.in_(texts))).all())
    recorded = 0
    for item in items:
        objective_id = objectives.get(item.objective)
        if objective_id is None:
            continue
        selected = answers[item.question.id]
        incorrect = selected != item.correct
        evidence = VerifiedAttempt(
            attempt_id=uuid5(UUID(attempt_id), item.question.id), objective_id=objective_id,
            outcome="incorrect" if incorrect else "correct",
            misconception_code=item.misconceptions.get(selected) if incorrect else None,
            observed_at=submitted_at.replace(tzinfo=UTC), provenance="demo",
            question_id=f"{quiz_id}:{item.question.id}", source="practice",
        )
        try:
            if record_verified_attempt(db, student_id, course_id, "student_learning", evidence) is not None:
                recorded += 1
        except HTTPException as error:
            if error.status_code == 404 and error.detail == AGENT_NOT_ENABLED:
                return recorded
            raise
    return recorded
