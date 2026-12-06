"""Trains the model and writes real evaluation numbers to metrics.json."""
import json
from pathlib import Path

import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score, precision_recall_curve, precision_score, recall_score

from ml.simulator import FEATURES, generate

OUT = Path(__file__).parent


def split_xy(rows):
    return [[r[f] for f in FEATURES] for r in rows], [r["is_fraud"] for r in rows]


def main():
    X_train, y_train = split_xy(generate(60_000, seed=1))
    X_val, y_val = split_xy(generate(20_000, seed=2))
    X_test, y_test = split_xy(generate(20_000, seed=3))

    model = RandomForestClassifier(n_estimators=100, min_samples_leaf=5, random_state=0)
    model.fit(X_train, y_train)

    # Choose the alert threshold on validation data, never on test data.
    p, r, t = precision_recall_curve(y_val, model.predict_proba(X_val)[:, 1])
    f1 = 2 * p[:-1] * r[:-1] / (p[:-1] + r[:-1] + 1e-12)
    threshold = float(t[f1.argmax()])

    pred = model.predict_proba(X_test)[:, 1] >= threshold
    metrics = {
        "data": "synthetic",
        "test_rows": len(y_test),
        "test_fraud_rows": sum(y_test),
        "precision": round(float(precision_score(y_test, pred)), 3),
        "recall": round(float(recall_score(y_test, pred)), 3),
        "f1": round(float(f1_score(y_test, pred)), 3),
        "threshold": round(threshold, 3),
    }
    joblib.dump({"model": model, "threshold": threshold}, OUT / "model.joblib")
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
