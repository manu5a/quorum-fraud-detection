"""Evaluation helpers: threshold choice and the metrics Quorum reports."""

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)


def choose_threshold(y_true, scores):
    """Alert line that gives the best F1 on validation data."""
    p, r, t = precision_recall_curve(y_true, scores)
    f1 = 2 * p[:-1] * r[:-1] / (p[:-1] + r[:-1] + 1e-12)
    return float(t[f1.argmax()])


def evaluate(y_true, scores, threshold):
    pred = scores >= threshold
    tn, fp, fn, tp = confusion_matrix(y_true, pred, labels=[0, 1]).ravel()
    return {
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, scores)), 4),
        "pr_auc": round(float(average_precision_score(y_true, scores)), 4),
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
    }


def _thin(x, y, max_points):
    """Keep about max_points points spaced evenly along the length of the curve,
    so steep parts keep their detail and long flat parts do not use up points."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if len(x) <= max_points:
        return x, y
    length = np.r_[0, np.cumsum(np.hypot(np.diff(x), np.diff(y)))]
    if length[-1] == 0:
        keep = np.linspace(0, len(x) - 1, max_points).round().astype(int)
    else:
        targets = np.linspace(0, length[-1], max_points)
        keep = np.searchsorted(length, targets).clip(0, len(x) - 1)
    keep = np.unique(np.r_[0, keep, len(x) - 1])
    return x[keep], y[keep]


def curves(y_true, scores, max_points=100):
    p, r, _ = precision_recall_curve(y_true, scores)
    fpr, tpr, _ = roc_curve(y_true, scores)
    r_thin, p_thin = _thin(r, p, max_points)
    f_thin, t_thin = _thin(fpr, tpr, max_points)
    return {
        "pr": {
            "precision": [round(float(v), 4) for v in p_thin],
            "recall": [round(float(v), 4) for v in r_thin],
        },
        "roc": {
            "fpr": [round(float(v), 4) for v in f_thin],
            "tpr": [round(float(v), 4) for v in t_thin],
        },
    }
