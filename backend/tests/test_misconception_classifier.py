"""Part B: the misconception classifier, its SYNTHETIC data, saved metrics and arithmetic veto."""
import csv
import hashlib
import json
import random

import pytest

from app.modules.ai_agent.learning import MISCONCEPTION_CODES
from app.modules.ai_agent.misconception_classifier import (
    MODEL_PATH, NONE, MisconceptionClassifier, classifier, normalize, numerically_correct,
)
from ml.misconceptions import train

MODEL = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
METRICS = json.loads(train.METRICS.read_text(encoding="utf-8"))


def test_the_dataset_is_synthetic_labelled_and_split_by_family():
    rows = train.load()
    assert len(rows) >= 900
    assert {row["label"] for row in rows} == set(MISCONCEPTION_CODES) | {NONE}
    train_rows, test_rows = train.split(rows)
    assert not {row["family"] for row in train_rows} & {row["family"] for row in test_rows}
    assert {row["label"] for row in test_rows} == {row["label"] for row in rows}
    assert "SYNTHETIC" in METRICS["data"] and "SYNTHETIC" in MODEL["note"]


def test_saved_metrics_match_the_dataset_and_beat_the_majority_baseline():
    assert METRICS["dataset_sha256"] == hashlib.sha256(train.DATA.read_bytes()).hexdigest()
    assert METRICS["test_macro_f1"] > METRICS["majority_baseline"]["test_macro_f1"] + 0.3
    assert METRICS["threshold"]["value"] == MODEL["threshold"]
    assert set(METRICS["per_class"]) == set(MISCONCEPTION_CODES) | {NONE}


def test_plain_python_scoring_reproduces_scikit_learn():
    rows = train.load()
    fitted = train.model(MODEL["alpha"]).fit(train.texts(rows), train.labels(rows))
    plain = MisconceptionClassifier(MODEL)
    sample = random.Random(3).sample(rows, 40)
    for row, values in zip(sample, fitted.predict_proba(train.texts(sample))):
        mine = plain.probabilities(row["text"])
        assert max(abs(mine[label] - value) for label, value in zip(fitted.classes_, values)) < 1e-5


@pytest.mark.parametrize(("message", "code"), [
    ("I think a /27 mask is 255.255.255.27. Is that right?", "prefix_to_mask_conversion"),
    ("a /27 has 32 usable hosts", "counts_reserved_addresses"),
    ("10110010 in decimal is 77", "reversed_bit_order"),
    ("172.32.4.9 is a private address", "private_range_confusion"),
])
def test_clear_misconceptions_are_suspected(message, code):
    diagnosis = classifier().diagnose(message)
    assert diagnosis is not None and diagnosis.code == code and diagnosis.confidence >= MODEL["threshold"]


@pytest.mark.parametrize("message", [
    "a /27 mask is 255.255.255.224", "How do I find the broadcast address?", "thanks!", "can you explain subnetting",
    "a /27 has 30 usable hosts", "10110010 in decimal is 178", "172.20.4.9 is a private address", "",
])
def test_correct_statements_and_questions_are_not_suspected(message):
    assert classifier().diagnose(message) is None


@pytest.mark.parametrize(("code", "message", "correct"), [
    ("counts_reserved_addresses", "the first usable host in 192.0.2.64/26 is 192.0.2.65", True),
    ("counts_reserved_addresses", "the first usable host in 192.0.2.64/26 is 192.0.2.64", False),
    ("mask_as_result", "192.168.6.246 AND 255.255.255.248 is 192.168.6.240", True),
    ("and_as_or", "1 AND 0 is 0", True),
    ("and_as_or", "1 AND 0 is 1", False),
    ("prefix_split_error", "10.1.2.3 and 10.1.3.4 are on different /24 networks", True),
    ("prefix_split_error", "10.1.2.3 and 10.1.3.4 are on the same /24", False),
    ("private_range_confusion", "10.27.116.66 is a private address", True),
    ("private_range_confusion", "172.32.4.9 is a private address", False),
    ("reversed_bit_order", "10110010 in decimal is 178", False),  # Not a code the veto checks.
])
def test_arithmetic_vetoes_a_suspicion_only_when_the_numbers_are_right(code, message, correct):
    assert numerically_correct(code, message) is correct


def test_normalize_never_raises_on_random_text():
    rng = random.Random(11)
    alphabet = "0123456789./ abcANDisprivate255"
    for _ in range(2000):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        normalize(text)
        classifier().diagnose(text)


def test_dataset_file_is_reproducible_from_the_builder():
    from ml.misconceptions.build_dataset import build
    with train.DATA.open(encoding="utf-8") as handle:
        assert list(csv.DictReader(handle)) == build()
