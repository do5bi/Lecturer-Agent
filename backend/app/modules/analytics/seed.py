"""SYNTHETIC Module 4 demo data for the fictional NET302 course.

Run after `python -m app.seed_development`:

    python -m app.modules.analytics.seed           # (re)load synthetic evidence
    python -m app.modules.analytics.seed --reset   # also clear approved demo interventions

Every evidence row is stored with provenance 'synthetic' and the UI labels it.
The three fictional students follow the demo story:
Week 3  subnet masks are weak for two students;
Week 7  the problem shows up in Subnetting, with Subnet masks as the likely root cause;
Week 12 after a mask-focused intervention approved at Week 7, fresh-question results improve.
"""

import argparse
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import build_engine
from app.core.identity import User, utc_now
from app.modules.analytics.models import (AnalyticsConcept, AnalyticsConsent, AnalyticsEvidence, AnalyticsPrerequisite,
                                          Intervention)
from app.modules.lecturer.course_models import LearningObjective


TERM_START = datetime(2026, 9, 7, 10, 0)  # A Monday: weeks run Monday to Sunday.
CONCEPTS = (("binary", "Binary numbers"), ("ip", "IP addressing"), ("mask", "Subnet masks"), ("subnet", "Subnetting"))
EDGES = (("binary", "ip"), ("binary", "mask"), ("ip", "subnet"), ("mask", "subnet"))
OBJECTIVE_HINTS = {
    "binary": "Convert IPv4 octets between binary",
    "ip": "Identify the network and host portions",
    "mask": "Select a prefix length",
    "subnet": "Calculate IPv4 network addresses",
}
MASK_ERR, BLOCK_ERR = "prefix_to_mask_conversion", "wrong_block_size"

# (week, day, concept, question, correct, misconception, source)
Row = tuple[int, int, str, str, bool, str | None, str]
STORY: dict[str, list[Row]] = {
    "maya.chen@example.test": [
        (1, 1, "binary", "bin-q1", True, None, "quiz"), (1, 3, "binary", "bin-q2", True, None, "quiz"),
        (2, 1, "binary", "bin-q3", True, None, "assignment"),
        (2, 2, "ip", "ip-q1", True, None, "quiz"), (2, 4, "ip", "ip-q2", True, None, "quiz"),
        (3, 0, "ip", "ip-q3", True, None, "lab"),
        (3, 1, "mask", "mask-q1", False, MASK_ERR, "quiz"), (3, 3, "mask", "mask-q2", True, None, "quiz"),
        (3, 5, "mask", "mask-q3", False, MASK_ERR, "lab"),
        (5, 2, "mask", "mask-q4", False, MASK_ERR, "quiz"),
        (5, 3, "subnet", "subnet-q1", False, BLOCK_ERR, "quiz"), (6, 1, "subnet", "subnet-q2", False, BLOCK_ERR, "lab"),
        (6, 4, "subnet", "subnet-q3", True, None, "assignment"), (7, 2, "subnet", "subnet-q4", False, BLOCK_ERR, "quiz"),
        # After the Week 7 intervention: fresh mask questions, one repeated (not fresh) question.
        (8, 2, "mask", "mask-q5", True, None, "quiz"), (8, 4, "mask", "mask-q6", False, None, "quiz"),
        (9, 1, "mask", "mask-q3", True, None, "lab"), (10, 2, "mask", "mask-q7", True, None, "quiz"),
        (11, 2, "mask", "mask-q8", True, None, "assignment"),
        (9, 3, "subnet", "subnet-q5", True, None, "quiz"), (10, 4, "subnet", "subnet-q6", True, None, "lab"),
        (11, 1, "subnet", "subnet-q7", False, None, "quiz"), (11, 4, "subnet", "subnet-q8", True, None, "quiz"),
        (12, 2, "subnet", "subnet-q9", True, None, "assignment"),
    ],
    "idris.rahman@example.test": [
        (1, 2, "binary", "bin-q1", True, None, "quiz"),  # Only one attempt: Binary stays "Not assessed" until Week 9.
        (2, 2, "ip", "ip-q1", True, None, "quiz"), (2, 4, "ip", "ip-q2", False, None, "quiz"),
        (3, 0, "ip", "ip-q3", True, None, "lab"), (3, 2, "ip", "ip-q4", True, None, "quiz"),
        (3, 1, "mask", "mask-q1", False, MASK_ERR, "quiz"), (3, 3, "mask", "mask-q2", False, MASK_ERR, "quiz"),
        (3, 5, "mask", "mask-q3", True, None, "lab"),
        (5, 2, "mask", "mask-q4", False, MASK_ERR, "quiz"),
        (5, 3, "subnet", "subnet-q1", False, None, "quiz"), (6, 1, "subnet", "subnet-q2", True, None, "lab"),
        (6, 4, "subnet", "subnet-q3", False, BLOCK_ERR, "assignment"), (7, 2, "subnet", "subnet-q4", False, BLOCK_ERR, "quiz"),
        (8, 2, "mask", "mask-q5", True, None, "quiz"), (8, 4, "mask", "mask-q6", True, None, "quiz"),
        (9, 1, "mask", "mask-q2", True, None, "lab"), (10, 2, "mask", "mask-q7", False, None, "quiz"),
        (11, 2, "mask", "mask-q8", True, None, "assignment"),
        (9, 2, "binary", "bin-q2", True, None, "quiz"),  # The suggested fresh Binary check.
        (9, 3, "subnet", "subnet-q5", False, None, "quiz"), (10, 4, "subnet", "subnet-q6", True, None, "lab"),
        (11, 1, "subnet", "subnet-q7", True, None, "quiz"), (11, 4, "subnet", "subnet-q8", True, None, "quiz"),
        (12, 2, "subnet", "subnet-q9", True, None, "assignment"),
    ],
    "sofia.reyes@example.test": [
        (1, 1, "binary", "bin-q1", True, None, "quiz"), (1, 3, "binary", "bin-q2", True, None, "quiz"),
        (2, 1, "binary", "bin-q3", False, None, "assignment"), (2, 3, "binary", "bin-q4", True, None, "quiz"),
        (2, 2, "ip", "ip-q1", True, None, "quiz"), (2, 4, "ip", "ip-q2", True, None, "quiz"),
        (3, 0, "ip", "ip-q3", True, None, "lab"),
        (3, 1, "mask", "mask-q1", False, None, "quiz"), (3, 3, "mask", "mask-q2", True, None, "quiz"),
        (3, 5, "mask", "mask-q3", True, None, "lab"),
        (5, 3, "subnet", "subnet-q1", True, None, "quiz"), (6, 1, "subnet", "subnet-q2", False, None, "lab"),
        (6, 4, "subnet", "subnet-q3", True, None, "assignment"), (7, 2, "subnet", "subnet-q4", True, None, "quiz"),
        (9, 1, "mask", "mask-q5", True, None, "quiz"),
        (9, 3, "subnet", "subnet-q5", True, None, "quiz"), (10, 4, "subnet", "subnet-q6", True, None, "lab"),
    ],
}


def at(week: int, day: int) -> datetime:
    return TERM_START + timedelta(days=7 * (week - 1) + day)


def ensure_graph(db: Session, course_id: str) -> dict[str, str]:
    ids = {}
    for position, (key, name) in enumerate(CONCEPTS):
        concept = db.scalar(select(AnalyticsConcept).where(AnalyticsConcept.course_id == course_id, AnalyticsConcept.key == key))
        if concept is None:
            concept = AnalyticsConcept(course_id=course_id, key=key, name=name, position=position)
            db.add(concept)
            db.flush()
        hint = OBJECTIVE_HINTS.get(key)
        if hint and concept.objective_id is None:
            concept.objective_id = db.scalar(select(LearningObjective.id).where(
                LearningObjective.course_id == course_id, LearningObjective.text.startswith(hint)))
        ids[key] = concept.id
    for before, after in EDGES:
        if db.get(AnalyticsPrerequisite, (ids[before], ids[after])) is None:
            db.add(AnalyticsPrerequisite(prerequisite_id=ids[before], concept_id=ids[after]))
    db.flush()
    return ids


def seed_synthetic(db: Session, course_id: str, students: dict[str, str], reset_interventions: bool = False) -> int:
    """Load the labelled synthetic story. `students` maps story email -> user ID."""
    ids = ensure_graph(db, course_id)
    db.execute(delete(AnalyticsEvidence).where(AnalyticsEvidence.course_id == course_id,
                                               AnalyticsEvidence.provenance == "synthetic"))
    if reset_interventions:
        db.execute(delete(Intervention).where(Intervention.course_id == course_id))
    count = 0
    for email, rows in STORY.items():
        student_id = students.get(email)
        if student_id is None:
            continue
        for week, day, concept, question, correct, misconception, source in rows:
            ts = at(week, day)
            db.add(AnalyticsEvidence(course_id=course_id, student_id=student_id, concept_id=ids[concept], source=source,
                                     question_id=question, correct=correct, misconception=misconception, ts=ts,
                                     provenance="synthetic", external_id=f"synthetic:{student_id}:{question}:{ts:%Y%m%d}"))
            count += 1
        consent = db.get(AnalyticsConsent, student_id) or AnalyticsConsent(student_id=student_id)
        consent.share_progress = consent.share_misconceptions = True
        consent.updated_at = utc_now()
        db.add(consent)
    db.commit()
    return count


def main() -> None:
    from app.seed_development import DEMO_COURSE_ID
    from app.modules.lecturer.course_models import Course

    parser = argparse.ArgumentParser(description="Load SYNTHETIC Module 4 demo evidence.")
    parser.add_argument("--reset", action="store_true", help="also delete approved interventions for the demo course")
    parser.add_argument("--graph-only", action="store_true",
                        help="create the concept graph only, with no evidence, for a clean live demo")
    args = parser.parse_args()
    engine = build_engine(Settings().database_url)
    try:
        with Session(engine) as db:
            if db.get(Course, DEMO_COURSE_ID) is None:
                raise SystemExit("Run `python -m app.seed_development` first to create the fictional NET302 course.")
            if args.graph_only:
                ensure_graph(db, DEMO_COURSE_ID)
                db.commit()
            else:
                students = dict(db.execute(select(User.email, User.id).where(User.email.in_(list(STORY)))).all())
                count = seed_synthetic(db, DEMO_COURSE_ID, students, args.reset)
    finally:
        engine.dispose()
    if args.graph_only:
        print("Concept graph ready. No evidence loaded.")
    else:
        print(f"Loaded {count} SYNTHETIC evidence rows for {len(students)} fictional students.")


if __name__ == "__main__":
    main()
