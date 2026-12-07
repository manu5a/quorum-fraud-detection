"""The business logic: scoring, alerts, risk levels, reasons and statistics."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select

from quorum.models import (
    STATUSES,
    FraudAlert,
    ModelMetric,
    Transaction,
    utcnow,
)

log = logging.getLogger("quorum.services")

FEATURE_LABELS = {
    "amount": "Amount",
    "hour": "Hour of day",
    "distance_km": "Distance from usual place",
    "txns_last_10min": "Payments in last 10 min",
    "new_device": "New device",
    "foreign": "Foreign payment",
}


def reference(tx_id):
    return f"TXN-{tx_id:06d}"


def alert_reference(alert_id):
    return f"ALT-{alert_id:06d}"


# ---- risk levels and reasons --------------------------------------------


def risk_cutoffs(threshold):
    """Low, Medium and High are measured against the alert line, so they still
    make sense whichever model is selected.
    Low: up to 2x the line. Medium: 2x to 4x. High: 4x or more (with caps)."""
    medium = max(threshold, min(2 * threshold, 0.5))
    high = max(medium, min(4 * threshold, 0.8))
    return medium, high


def risk_level(probability, threshold):
    if probability < threshold:
        return None
    medium, high = risk_cutoffs(threshold)
    if probability >= high:
        return "High"
    if probability >= medium:
        return "Medium"
    return "Low"


def _describe(feature, value):
    if feature == "amount":
        return f"amount €{value:,.2f}"
    if feature == "hour":
        return f"payment at {int(value):02d}:00"
    if feature == "distance_km":
        return f"{value:,.0f} km from the usual place"
    if feature == "txns_last_10min":
        n = int(value)
        return f"{n} payment{'s' if n != 1 else ''} in the last 10 minutes"
    if feature == "new_device":
        return "new device" if value else None
    if feature == "foreign":
        return "foreign payment" if value else None
    return None


def reason_text(explanation, top=3):
    """A short sentence naming the details that pushed the score up the most."""
    if not explanation:
        return "No explanation available."
    pushing_up = sorted(
        (c for c in explanation["contributions"] if c["contribution"] > 0),
        key=lambda c: -c["contribution"],
    )
    parts = [p for c in pushing_up if (p := _describe(c["feature"], c["value"]))][:top]
    if not parts:
        return "Score is above the alert line, but no single detail stands out."
    return "Main factors: " + ", ".join(parts) + "."


# ---- scoring -------------------------------------------------------------


def build_alert(tx, probability, threshold, explanation, now):
    level = risk_level(probability, threshold)
    if level is None:
        return None
    return FraudAlert(
        transaction=tx,
        risk_level=level,
        status="New",
        reason=reason_text(explanation),
        created_at=now,
        updated_at=now,
    )


def score_and_store(session, scorer, features, source="manual", label=None):
    row = dict(features)
    probability = float(scorer.probabilities([row])[0])
    explanation = scorer.explain([row])[0]
    flagged = probability >= scorer.threshold
    now = utcnow()
    tx = Transaction(
        created_at=now,
        amount=row["amount"],
        hour=row["hour"],
        distance_km=row["distance_km"],
        txns_last_10min=row["txns_last_10min"],
        new_device=bool(row["new_device"]),
        foreign=bool(row["foreign"]),
        fraud_probability=probability,
        flagged=flagged,
        source=source,
        simulated_label=label,
        model_name=scorer.name,
        model_run_id=scorer.run_id,
        explanation=explanation,
    )
    session.add(tx)
    alert = build_alert(tx, probability, scorer.threshold, explanation, now) if flagged else None
    if alert:
        session.add(alert)
    session.commit()
    log.info(
        "scored %s p=%.4f flagged=%s source=%s",
        reference(tx.id),
        probability,
        flagged,
        source,
    )
    return tx, alert


def ensure_explanation(session, scorer, tx):
    """Seeded history is explained lazily, the first time someone opens it."""
    if tx.explanation is None:
        tx.explanation = scorer.explain(
            [
                {
                    "amount": tx.amount,
                    "hour": tx.hour,
                    "distance_km": tx.distance_km,
                    "txns_last_10min": tx.txns_last_10min,
                    "new_device": int(tx.new_device),
                    "foreign": int(tx.foreign),
                }
            ]
        )[0]
        session.commit()
    return tx.explanation


# ---- serialising -----------------------------------------------------------


def iso(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z") if dt else None


def alert_summary(alert):
    return {
        "id": alert.id,
        "reference": alert_reference(alert.id),
        "risk_level": alert.risk_level,
        "status": alert.status,
        "assigned_to": alert.assigned_to,
        "updated_at": iso(alert.updated_at),
    }


def transaction_dict(tx, detail=False):
    out = {
        "id": tx.id,
        "reference": reference(tx.id),
        "created_at": iso(tx.created_at),
        "amount": round(tx.amount, 2),
        "hour": tx.hour,
        "distance_km": round(tx.distance_km, 1),
        "txns_last_10min": tx.txns_last_10min,
        "new_device": tx.new_device,
        "foreign": tx.foreign,
        "fraud_probability": round(tx.fraud_probability, 4),
        "flagged": tx.flagged,
        "alert": alert_summary(tx.alert) if tx.alert else None,
    }
    if detail:
        out.update(
            source=tx.source,
            simulated_label=tx.simulated_label,
            model_name=tx.model_name,
            model_run_id=tx.model_run_id,
            explanation=tx.explanation,
        )
    return out


def alert_dict(alert, detail=False):
    tx = alert.transaction
    out = {
        "id": alert.id,
        "reference": alert_reference(alert.id),
        "transaction_id": tx.id,
        "transaction_reference": reference(tx.id),
        "risk_level": alert.risk_level,
        "status": alert.status,
        "reason": alert.reason,
        "assigned_to": alert.assigned_to,
        "notes": alert.notes,
        "created_at": iso(alert.created_at),
        "updated_at": iso(alert.updated_at),
        "amount": round(tx.amount, 2),
        "fraud_probability": round(tx.fraud_probability, 4),
    }
    if detail:
        out["transaction"] = transaction_dict(tx, detail=True)
    return out


# ---- model metrics ---------------------------------------------------------


def sync_metrics(session, metrics):
    """Copy a training run's metrics into the database (once per run)."""
    run_id = metrics["run_id"]
    if session.scalar(select(func.count()).select_from(ModelMetric).where(ModelMetric.run_id == run_id)):
        return False
    trained_at = datetime.fromisoformat(metrics["trained_at"])
    for name, m in metrics["models"].items():
        selected = name == metrics["selected"]
        details = {
            "validation_pr_auc": m["validation_pr_auc"],
            "train_seconds": m["train_seconds"],
            "curves": m["curves"],
        }
        if selected:
            details.update(
                feature_importance=metrics["feature_importance"],
                importance_unit=metrics["importance_unit"],
                selection_rule=metrics["selection_rule"],
                train_rows=metrics["train_rows"],
                validation_rows=metrics["validation_rows"],
                test_rows=metrics["test_rows"],
                test_fraud_rows=metrics["test_fraud_rows"],
            )
        cm = m["confusion_matrix"]
        session.add(
            ModelMetric(
                run_id=run_id,
                model_name=name,
                is_selected=selected,
                threshold=m["threshold"],
                precision_score=m["precision"],
                recall_score=m["recall"],
                f1_score=m["f1"],
                roc_auc=m["roc_auc"],
                pr_auc=m["pr_auc"],
                tn=cm["tn"],
                fp=cm["fp"],
                fn=cm["fn"],
                tp=cm["tp"],
                trained_at=trained_at,
                details=details,
            )
        )
    session.commit()
    log.info("saved metrics for model run %s", run_id)
    return True


def metric_dict(row):
    return {
        "name": row.model_name,
        "selected": row.is_selected,
        "threshold": row.threshold,
        "precision": row.precision_score,
        "recall": row.recall_score,
        "f1": row.f1_score,
        "roc_auc": row.roc_auc,
        "pr_auc": row.pr_auc,
        "validation_pr_auc": row.details.get("validation_pr_auc"),
        "confusion_matrix": {"tn": row.tn, "fp": row.fp, "fn": row.fn, "tp": row.tp},
        "curves": row.details.get("curves"),
    }


def latest_metrics(session, run_id=None):
    if run_id is None:
        run_id = session.scalar(
            select(ModelMetric.run_id).order_by(ModelMetric.created_at.desc(), ModelMetric.id.desc()).limit(1)
        )
    if run_id is None:
        return None
    rows = session.scalars(
        select(ModelMetric).where(ModelMetric.run_id == run_id).order_by(ModelMetric.id)
    ).all()
    selected = next((r for r in rows if r.is_selected), rows[0])
    return {
        "run_id": run_id,
        "trained_at": iso(selected.trained_at),
        "data": "synthetic",
        "selected": selected.model_name,
        "selection_rule": selected.details.get("selection_rule"),
        "train_rows": selected.details.get("train_rows"),
        "validation_rows": selected.details.get("validation_rows"),
        "test_rows": selected.details.get("test_rows"),
        "test_fraud_rows": selected.details.get("test_fraud_rows"),
        "feature_importance": selected.details.get("feature_importance", []),
        "importance_unit": selected.details.get("importance_unit"),
        "models": [metric_dict(r) for r in rows],
    }


# ---- dashboard statistics --------------------------------------------------


def _day_expr(session, column):
    """The calendar day (UTC) of a timestamp, as text. SQLite and PostgreSQL differ."""
    if session.get_bind().dialect.name == "postgresql":
        return func.to_char(func.timezone("UTC", column), "YYYY-MM-DD")
    return func.strftime("%Y-%m-%d", column)


def _rate(num, den):
    return round(num / den, 4) if den else None


def dashboard_stats(session, start=None, end=None):
    tx_filters, alert_filters = [], []
    if start:
        tx_filters.append(Transaction.created_at >= start)
        alert_filters.append(FraudAlert.created_at >= start)
    if end:
        tx_filters.append(Transaction.created_at < end)
        alert_filters.append(FraudAlert.created_at < end)

    def count_where(*conds):
        return int(
            session.scalar(select(func.count()).select_from(Transaction).where(*tx_filters, *conds)) or 0
        )

    total = count_where()
    flagged = count_where(Transaction.flagged.is_(True))
    labelled_frauds = count_where(Transaction.simulated_label.is_(True))
    labelled_frauds_flagged = count_where(
        Transaction.simulated_label.is_(True), Transaction.flagged.is_(True)
    )

    by_status = dict.fromkeys(STATUSES, 0)
    for status, n in session.execute(
        select(FraudAlert.status, func.count()).where(*alert_filters).group_by(FraudAlert.status)
    ):
        by_status[status] = int(n)
    reviewed = by_status["Confirmed Fraud"] + by_status["False Positive"]

    # one row per day: transactions, suspicious and confirmed-fraud counts
    day = _day_expr(session, Transaction.created_at).label("day")
    rows = session.execute(
        select(
            day,
            func.count(),
            func.sum(case((Transaction.flagged.is_(True), 1), else_=0)),
        )
        .where(*tx_filters)
        .group_by(day)
        .order_by(day)
    ).all()
    confirmed_by_day = dict(
        session.execute(
            select(_day_expr(session, FraudAlert.created_at).label("d"), func.count())
            .where(*alert_filters, FraudAlert.status == "Confirmed Fraud")
            .group_by("d")
        ).all()
    )
    by_day = {r[0]: (int(r[1]), int(r[2] or 0)) for r in rows}

    # fill days with no activity so charts have no gaps
    if by_day:
        first = datetime.strptime(start.strftime("%Y-%m-%d") if start else min(by_day), "%Y-%m-%d")
        last_text = (end - timedelta(days=1)).strftime("%Y-%m-%d") if end else max(by_day)
        last = datetime.strptime(last_text, "%Y-%m-%d")
        last = max(last, datetime.strptime(max(by_day), "%Y-%m-%d")) if not end else last
        first = max(first, last - timedelta(days=365))
        daily, cursor = [], first
        while cursor <= last:
            key = cursor.strftime("%Y-%m-%d")
            n, s = by_day.get(key, (0, 0))
            daily.append(
                {
                    "date": key,
                    "transactions": n,
                    "suspicious": s,
                    "confirmed_fraud": int(confirmed_by_day.get(key, 0)),
                }
            )
            cursor += timedelta(days=1)
    else:
        daily = []

    recent = session.scalars(
        select(FraudAlert)
        .where(*alert_filters)
        .order_by(FraudAlert.created_at.desc(), FraudAlert.id.desc())
        .limit(8)
    ).all()
    metrics = latest_metrics(session)
    selected = next((m for m in metrics["models"] if m["selected"]), None) if metrics else None

    return {
        "range": {
            "from": start.strftime("%Y-%m-%d") if start else None,
            "to": (end - timedelta(days=1)).strftime("%Y-%m-%d") if end else None,
        },
        "totals": {
            "transactions": total,
            "suspicious": flagged,
            "new_alerts": by_status["New"],
            "under_review": by_status["Under Review"],
            "confirmed_fraud": by_status["Confirmed Fraud"],
            "false_positives": by_status["False Positive"],
            "labelled_frauds": labelled_frauds,
            "labelled_frauds_flagged": labelled_frauds_flagged,
        },
        "rates": {
            "suspicious_rate": _rate(flagged, total),
            "false_positive_rate": _rate(by_status["False Positive"], reviewed),
            "fraud_detection_rate": _rate(labelled_frauds_flagged, labelled_frauds),
        },
        "daily": daily,
        "recent_alerts": [alert_dict(a) for a in recent],
        "model": {
            "name": selected["name"],
            **{k: selected[k] for k in ("precision", "recall", "f1", "roc_auc", "pr_auc")},
        }
        if selected
        else None,
    }
