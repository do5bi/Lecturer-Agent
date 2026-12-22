"""Train the misconception classifier on the SYNTHETIC dataset and export it as JSON.

TF-IDF (word 1-2 grams over normalized text) + multinomial logistic regression.
Whole paraphrase families are held out for the test set. The confidence threshold
is chosen on out-of-fold predictions from the training families only, never on the
test set. The metrics describe a model fitted on the training families only. The shipped
model is then refitted on every family with the same settings and threshold.

Run from backend:  uv run --locked --managed-python python -m ml.misconceptions.train
"""
import csv
import hashlib
import json
from pathlib import Path
import random

import numpy as np
import sklearn
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_recall_fscore_support
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline

from app.modules.ai_agent.learning import MISCONCEPTION_CODES
from app.modules.ai_agent.misconception_classifier import (
    MODEL_PATH, NONE, MisconceptionClassifier, normalize, numerically_correct,
)

HERE = Path(__file__).parent
DATA = HERE / "synthetic_messages.csv"
METRICS = HERE / "metrics.json"
SEED = 20261222
NGRAMS = (1, 2)
# A check question is cheap for a student, so a moderate precision is acceptable,
# but correct statements should rarely trigger one.
TARGET_PRECISION = 0.75
MAX_NONE_FLAGGED = 0.03
THRESHOLDS = [round(0.4 + 0.05 * step, 2) for step in range(12)]  # 0.40 to 0.95
ALPHA_GRID = (1.0, 0.3, 0.1, 0.03)  # alpha = 1/C


def load() -> list[dict]:
    with DATA.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def split(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Hold out about a third of each label's families, at least one, for testing."""
    rng = random.Random(SEED)
    families: dict[str, list[str]] = {}
    for row in rows:
        names = families.setdefault(row["label"], [])
        if row["family"] not in names:
            names.append(row["family"])
    test_families = set()
    for names in families.values():
        shuffled = sorted(names)
        rng.shuffle(shuffled)
        test_families.update(shuffled[:max(1, round(len(shuffled) / 3))])
    return ([row for row in rows if row["family"] not in test_families],
            [row for row in rows if row["family"] in test_families])


def model(alpha: float):
    return make_pipeline(
        TfidfVectorizer(ngram_range=NGRAMS, sublinear_tf=True, min_df=2),
        LogisticRegression(alpha=alpha, max_iter=5000, class_weight="balanced"),
    )


def texts(rows):
    return [normalize(row["text"]) for row in rows]


def labels(rows):
    return [row["label"] for row in rows]


def raw(rows):
    return [row["text"] for row in rows]


def out_of_fold(rows: list[dict], c: float) -> tuple[np.ndarray, list[str]]:
    groups = [row["family"] for row in rows]
    probabilities = None
    classes = sorted(set(labels(rows)))
    for train_index, test_index in GroupKFold(n_splits=5).split(rows, groups=groups):
        fitted = model(c).fit(texts([rows[i] for i in train_index]), labels([rows[i] for i in train_index]))
        part = fitted.predict_proba(texts([rows[i] for i in test_index]))
        if probabilities is None:
            probabilities = np.zeros((len(rows), len(classes)))
        columns = [classes.index(label) for label in fitted.classes_]
        for row_index, values in zip(test_index, part):
            probabilities[row_index, columns] = values
    return probabilities, classes


def flagged_stats(probabilities: np.ndarray, classes: list[str], truth: list[str], threshold: float,
                  raw: list[str] | None = None) -> dict:
    """How the 'show a check question' decision behaves at a threshold.

    With raw texts, a suspicion is also dropped when the ipaddress checker shows the student's numbers
    are right, exactly as the API does.
    """
    predicted = [classes[i] for i in probabilities.argmax(axis=1)]
    confidence = probabilities.max(axis=1)
    raw = raw or [None] * len(truth)
    flagged = [(p, t) for p, t, c, text in zip(predicted, truth, confidence, raw)
               if p != NONE and c >= threshold and not (text and numerically_correct(p, text))]
    misconception_rows = sum(t != NONE for t in truth)
    none_rows = sum(t == NONE for t in truth)
    return {
        "threshold": round(threshold, 2),
        "flagged": len(flagged),
        "precision_of_flagged": round(sum(p == t for p, t in flagged) / len(flagged), 3) if flagged else None,
        "misconception_rows_caught_with_right_code": round(sum(p == t for p, t in flagged) / misconception_rows, 3),
        "none_rows_wrongly_flagged": round(sum(t == NONE for _, t in flagged) / none_rows, 3),
    }


def choose_threshold(probabilities, classes, truth, raw) -> tuple[float, float]:
    """Smallest threshold meeting both targets on out-of-fold data. Returns (threshold, rows caught)."""
    for threshold in THRESHOLDS:
        stats = flagged_stats(probabilities, classes, truth, threshold, raw)
        if ((stats["precision_of_flagged"] or 0) >= TARGET_PRECISION
                and stats["none_rows_wrongly_flagged"] <= MAX_NONE_FLAGGED):
            return threshold, stats["misconception_rows_caught_with_right_code"]
    return THRESHOLDS[-1], 0.0


def export(pipeline, threshold: float, alpha: float) -> dict:
    vectorizer, classifier = pipeline.steps[0][1], pipeline.steps[1][1]
    return {
        "note": "SYNTHETIC training data only. A suspicion is never evidence.",
        "classes": [str(label) for label in classifier.classes_],
        "vocabulary": {term: int(index) for term, index in sorted(vectorizer.vocabulary_.items())},
        "idf": [round(float(value), 8) for value in vectorizer.idf_],
        "coef": [[round(float(value), 8) for value in row] for row in classifier.coef_],
        "intercept": [round(float(value), 8) for value in classifier.intercept_],
        "ngram_range": list(NGRAMS),
        "sublinear_tf": True,
        "threshold": threshold,
        "alpha": alpha,
    }


def main() -> None:
    rows = load()
    unknown = {row["label"] for row in rows} - set(MISCONCEPTION_CODES) - {NONE}
    if unknown:
        raise SystemExit(f"Labels outside MISCONCEPTION_CODES: {sorted(unknown)}")
    train, test = split(rows)
    assert not {row["family"] for row in train} & {row["family"] for row in test}

    # Choose the regularization and threshold by family-grouped cross-validation on the
    # training rows only: most misconception rows caught at the targets, then macro-F1.
    scores, choices = {}, {}
    for c in ALPHA_GRID:
        probabilities, classes = out_of_fold(train, c)
        predicted = [classes[i] for i in probabilities.argmax(axis=1)]
        scores[c] = f1_score(labels(train), predicted, average="macro")
        choices[c] = choose_threshold(probabilities, classes, labels(train), raw(train))
    best_c = max(ALPHA_GRID, key=lambda c: (choices[c][1], scores[c]))
    threshold = choices[best_c][0]
    probabilities, classes = out_of_fold(train, best_c)

    pipeline = model(best_c).fit(texts(train), labels(train))
    predicted = list(pipeline.predict(texts(test)))
    baseline = DummyClassifier(strategy="most_frequent").fit(texts(train), labels(train))
    baseline_predicted = list(baseline.predict(texts(test)))
    order = sorted(set(labels(rows)))
    precision, recall, f1, support = precision_recall_fscore_support(
        labels(test), predicted, labels=order, average=None, zero_division=0)
    _, base_recall, _, _ = precision_recall_fscore_support(
        labels(test), baseline_predicted, labels=order, average=None, zero_division=0)

    final = model(best_c).fit(texts(rows), labels(rows))
    data = export(final, threshold, best_c)
    # The API scores in plain Python. Check that it reproduces scikit-learn before saving.
    plain = MisconceptionClassifier(data)
    for row, values in zip(rows, final.predict_proba(texts(rows))):
        mine = plain.probabilities(row["text"])
        assert max(abs(mine[label] - value) for label, value in zip(final.classes_, values)) < 1e-5, row["text"]

    test_probabilities = pipeline.predict_proba(texts(test))
    metrics = {
        "data": "SYNTHETIC student-style sentences generated by build_dataset.py; no real student text.",
        "dataset_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "rows": {"train": len(train), "test": len(test)},
        "families": {"train": len({r['family'] for r in train}), "test": len({r['family'] for r in test})},
        "split": "whole paraphrase families held out for test (about a third per label, at least one)",
        "model": f"TF-IDF word {NGRAMS[0]}-{NGRAMS[1]} grams (sublinear tf, min_df 2) + logistic regression, "
                 f"class_weight balanced, alpha={best_c} (C={1 / best_c:g}) chosen by 5-fold GroupKFold on train",
        "cv_by_alpha": {str(c): {"macro_f1": round(scores[c], 3), "threshold": choices[c][0],
                                 "caught_at_threshold": choices[c][1]} for c in ALPHA_GRID},
        "test_macro_f1": round(f1_score(labels(test), predicted, average="macro"), 3),
        "test_accuracy": round(sum(p == t for p, t in zip(predicted, labels(test))) / len(test), 3),
        "majority_baseline": {
            "predicts": str(baseline_predicted[0]),
            "test_macro_f1": round(f1_score(labels(test), baseline_predicted, average="macro", zero_division=0), 3),
            "test_accuracy": round(sum(p == t for p, t in zip(baseline_predicted, labels(test))) / len(test), 3),
        },
        "per_class": {label: {"test_rows": int(s), "precision": round(float(p), 3), "recall": round(float(r), 3),
                              "f1": round(float(f), 3), "baseline_recall": round(float(b), 3)}
                      for label, p, r, f, s, b in zip(order, precision, recall, f1, support, base_recall)},
        "threshold": {"value": threshold, "chosen_on": "out-of-fold train predictions",
                      "target_precision_of_flagged": TARGET_PRECISION, "max_none_flagged": MAX_NONE_FLAGGED,
                      "train_out_of_fold": flagged_stats(probabilities, classes, labels(train), threshold, raw(train)),
                      "test": flagged_stats(test_probabilities, list(pipeline.classes_), labels(test), threshold, raw(test)),
                      "test_without_arithmetic_veto": flagged_stats(
                          test_probabilities, list(pipeline.classes_), labels(test), threshold)},
        "shipped_model": f"refitted on all {len(rows)} rows ({len({r['family'] for r in rows})} families) with the "
                         "same alpha and threshold; the test numbers above come from the train-only fit",
        "sklearn_version": sklearn.__version__,
    }
    MODEL_PATH.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    METRICS.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: metrics[key] for key in ("rows", "families", "cv_by_alpha", "test_macro_f1",
                                                     "test_accuracy", "majority_baseline", "threshold")}, indent=2))
    for label, values in metrics["per_class"].items():
        print(f"{label:28} rows={values['test_rows']:3} recall={values['recall']:.3f} "
              f"precision={values['precision']:.3f} baseline_recall={values['baseline_recall']:.3f}")


if __name__ == "__main__":
    main()
