"""Trains three models, compares them, keeps the best one.

Run with:  python -m ml.train
Writes model.joblib and metrics.json into ml/artifacts (or the folder you pass).
"""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import average_precision_score

from ml.evaluate import choose_threshold, curves, evaluate
from ml.explain import Explainer
from ml.models import build_candidates
from ml.simulator import FEATURES, generate

DEFAULT_OUT = Path(__file__).parent / "artifacts"
FEATURE_LABELS = {
    "amount": "Amount",
    "hour": "Hour of day",
    "distance_km": "Distance from usual place",
    "txns_last_10min": "Payments in last 10 min",
    "new_device": "New device",
    "foreign": "Foreign payment",
}
SELECTION_RULE = (
    "The model with the highest PR-AUC on the validation set is selected. "
    "PR-AUC suits rare-fraud data, and the test set is never used to choose."
)


def to_arrays(rows):
    X = np.array([[r[f] for f in FEATURES] for r in rows], dtype=float)
    y = np.array([r["is_fraud"] for r in rows], dtype=int)
    return X, y


def train(
    out_dir=DEFAULT_OUT,
    n_train=60_000,
    n_val=20_000,
    n_test=20_000,
    importance_rows=2000,
    force_model=None,
):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    X_train, y_train = to_arrays(generate(n_train, seed=1))
    X_val, y_val = to_arrays(generate(n_val, seed=2))
    X_test, y_test = to_arrays(generate(n_test, seed=3))

    fitted, results = {}, {}
    for name, model in build_candidates().items():
        started = time.time()
        model.fit(X_train, y_train)
        seconds = round(time.time() - started, 1)
        val_scores = model.predict_proba(X_val)[:, 1]
        test_scores = model.predict_proba(X_test)[:, 1]
        # The alert line is chosen on validation data, never on test data.
        threshold = choose_threshold(y_val, val_scores)
        results[name] = {
            **evaluate(y_test, test_scores, threshold),
            "validation_pr_auc": round(float(average_precision_score(y_val, val_scores)), 4),
            "train_seconds": seconds,
            "curves": curves(y_test, test_scores),
        }
        fitted[name] = (model, threshold)
        print(f"{name}: {seconds}s  PR-AUC {results[name]['pr_auc']}", file=sys.stderr)

    if force_model:
        if force_model not in results:
            raise ValueError(f"Unknown model {force_model!r}. Choose from {list(results)}")
        selected = force_model
        rule = f"Chosen manually: {force_model}."
    else:
        selected = max(results, key=lambda n: results[n]["validation_pr_auc"])
        rule = SELECTION_RULE
    model, threshold = fitted[selected]

    background = X_train[:100]
    explainer = Explainer(model, background)
    _, contrib = explainer.explain(X_test[:importance_rows])
    importance = np.abs(contrib).mean(axis=0)
    feature_importance = sorted(
        (
            {
                "feature": f,
                "label": FEATURE_LABELS[f],
                "importance": round(float(v), 4),
            }
            for f, v in zip(FEATURES, importance, strict=True)
        ),
        key=lambda d: -d["importance"],
    )

    now = datetime.now(UTC)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    metrics = {
        "run_id": run_id,
        "trained_at": now.isoformat(),
        "data": "synthetic",
        "train_rows": n_train,
        "validation_rows": n_val,
        "test_rows": n_test,
        "test_fraud_rows": int(y_test.sum()),
        "selected": selected,
        "selection_rule": rule,
        "importance_unit": explainer.unit,
        "feature_importance": feature_importance,
        "models": results,
    }
    joblib.dump(
        {
            "name": selected,
            "model": model,
            "threshold": threshold,
            "features": FEATURES,
            "background": background,
            "run_id": run_id,
            "trained_at": now.isoformat(),
        },
        out_dir / "model.joblib",
    )
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    return metrics


def main():
    parser = argparse.ArgumentParser(description="Train and compare the Quorum models.")
    parser.add_argument("out", nargs="?", default=str(DEFAULT_OUT), help="output folder")
    parser.add_argument("--model", help="force a model instead of choosing by validation PR-AUC")
    args = parser.parse_args()
    metrics = train(args.out, force_model=args.model)
    summary = {
        name: {k: m[k] for k in ("precision", "recall", "f1", "roc_auc", "pr_auc", "threshold")}
        for name, m in metrics["models"].items()
    }
    print(json.dumps({"selected": metrics["selected"], "models": summary}, indent=2))


if __name__ == "__main__":
    main()
