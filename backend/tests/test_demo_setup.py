"""The two demo databases: the synthetic story and the clean live demo. Fictional data only."""
import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.analytics import seed as analytics_seed
from app.modules.analytics.models import AnalyticsConcept, AnalyticsEvidence
from app.seed_development import DEMO_COURSE_ID, seed
from test_courses import PASSWORD, store, test_hash  # noqa: F401  (pytest fixtures)


def run_seed(monkeypatch, *arguments):
    monkeypatch.setattr(sys, "argv", ["seed", *arguments])
    analytics_seed.main()


def counts(engine):
    with Session(engine) as db:
        concepts = db.scalar(select(func.count()).select_from(AnalyticsConcept)
                             .where(AnalyticsConcept.course_id == DEMO_COURSE_ID))
        evidence = dict(db.execute(select(AnalyticsEvidence.provenance, func.count())
                                   .group_by(AnalyticsEvidence.provenance)).all())
    return concepts, evidence


def test_graph_only_creates_the_concept_graph_without_any_evidence(store, monkeypatch, capsys):
    _, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
    run_seed(monkeypatch, "--graph-only")
    assert counts(engine) == (4, {})
    assert "No evidence loaded" in capsys.readouterr().out
    run_seed(monkeypatch, "--graph-only")  # Idempotent.
    assert counts(engine) == (4, {})


def test_reset_loads_only_labelled_synthetic_evidence(store, monkeypatch):
    _, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
    run_seed(monkeypatch, "--reset")
    concepts, evidence = counts(engine)
    assert concepts == 4 and set(evidence) == {"synthetic"} and evidence["synthetic"] > 0
