"""Fictional, server-scored practice catalog for the existing development course."""

from dataclasses import dataclass

from app.modules.student.schemas import Question, Quiz
from app.seed_development import DEMO_COURSE_ID


QUIZ_ID = "0cd663fa-d586-421a-96cb-40cf67b55df1"


@dataclass(frozen=True)
class Item:
    question: Question
    correct: int
    explanation: str


ITEMS = (
    Item(Question(id="network", prompt="Which address identifies the network containing 192.0.2.39/27?",
                  options=("192.0.2.0", "192.0.2.32", "192.0.2.39", "192.0.2.63")), 1,
         "A /27 has blocks of 32 addresses. The block containing .39 starts at .32."),
    Item(Question(id="broadcast", prompt="What is the broadcast address for 192.0.2.32/27?",
                  options=("192.0.2.32", "192.0.2.33", "192.0.2.62", "192.0.2.63")), 3,
         "The next block starts at .64. Its preceding address, .63, has every host bit set."),
    Item(Question(id="hosts", prompt="How many usable host addresses are in a traditional IPv4 /27 subnet?",
                  options=("16", "27", "30", "32")), 2,
         "Five host bits give 32 addresses. In this subnet the network and broadcast addresses are reserved."),
)


def catalog(course_id: str) -> list[Quiz]:
    if course_id != DEMO_COURSE_ID:
        return []
    return [Quiz(id=QUIZ_ID, title="Subnetting fundamentals",
                 instructions="Choose one answer for each question. Review the explanations after submitting.",
                 questions=[item.question for item in ITEMS])]
