"""The JSON API."""

import json
import logging
import math

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import func, select, text
from sqlalchemy.orm import selectinload

from quorum import services, validation
from quorum.errors import ApiError
from quorum.extensions import limiter
from quorum.models import STATUSES, FraudAlert, Transaction, utcnow

log = logging.getLogger("quorum.api")
bp = Blueprint("api", __name__)


def ctx():
    return current_app.extensions["quorum"]


def db():
    if "db" not in g:
        g.db = ctx().session_factory()
    return g.db


def page_of(items, total, page, per_page):
    return {
        "items": items,
        "page": page,
        "per_page": per_page,
        "total": total,
        "pages": max(1, math.ceil(total / per_page)),
    }


@bp.get("/health")
@limiter.exempt
def health():
    try:
        db().execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        log.exception("database health check failed")
        database = "unavailable"
    body = {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "model": ctx().scorer.name,
        "model_run_id": ctx().scorer.run_id,
    }
    return jsonify(body), 200 if database == "ok" else 503


@bp.get("/investigators")
def investigators():
    return jsonify(items=ctx().config.investigators)


# ---- scoring -----------------------------------------------------------------


@bp.post("/score")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_SCORE"])
def score():
    try:
        body = json.loads(request.get_data() or b"null")
    except ValueError:
        raise ApiError(400, "invalid_json", "The request body must be valid JSON.") from None
    features, source, label = validation.parse_score_body(body)
    scorer = ctx().scorer
    tx, alert = services.score_and_store(db(), scorer, features, source, label)
    return (
        jsonify(
            transaction_id=tx.id,
            reference=services.reference(tx.id),
            fraud_probability=round(tx.fraud_probability, 4),
            flagged=tx.flagged,
            threshold=round(scorer.threshold, 4),
            risk_level=alert.risk_level if alert else None,
            alert_id=alert.id if alert else None,
            reason=alert.reason if alert else None,
            model=scorer.name,
            explanation=tx.explanation,
        ),
        201,
    )


# ---- transactions ------------------------------------------------------------

TX_SORTS = {
    "created_at": Transaction.created_at,
    "fraud_probability": Transaction.fraud_probability,
    "amount": Transaction.amount,
}


@bp.get("/transactions")
def list_transactions():
    problems = []
    page, per_page = validation.pagination(request.args, problems)
    result = validation.choice_param(
        request.args, "result", ("all", "legitimate", "suspicious"), "all", problems
    )
    min_amount = validation.float_param(request.args, "min_amount", problems)
    max_amount = validation.float_param(request.args, "max_amount", problems)
    sort = validation.choice_param(request.args, "sort", tuple(TX_SORTS), "created_at", problems)
    order = validation.choice_param(request.args, "order", ("asc", "desc"), "desc", problems)
    start, end = validation.date_range(request.args, problems)
    ref = validation.parse_reference(request.args.get("q"), problems)
    validation.raise_if(problems)

    conds = []
    if result == "legitimate":
        conds.append(Transaction.flagged.is_(False))
    elif result == "suspicious":
        conds.append(Transaction.flagged.is_(True))
    if min_amount is not None:
        conds.append(Transaction.amount >= min_amount)
    if max_amount is not None:
        conds.append(Transaction.amount <= max_amount)
    if start:
        conds.append(Transaction.created_at >= start)
    if end:
        conds.append(Transaction.created_at < end)
    if ref:
        conds.append(Transaction.id == ref[1])

    session = db()
    total = session.scalar(select(func.count()).select_from(Transaction).where(*conds)) or 0
    column = TX_SORTS[sort]
    direction = column.asc() if order == "asc" else column.desc()
    tie = Transaction.id.asc() if order == "asc" else Transaction.id.desc()
    rows = session.scalars(
        select(Transaction)
        .where(*conds)
        .options(selectinload(Transaction.alert))
        .order_by(direction, tie)
        .limit(per_page)
        .offset((page - 1) * per_page)
    ).all()
    return jsonify(page_of([services.transaction_dict(t) for t in rows], total, page, per_page))


@bp.get("/transactions/<int:tx_id>")
def get_transaction(tx_id):
    session = db()
    tx = session.get(Transaction, tx_id)
    if tx is None:
        raise ApiError(404, "not_found", f"Transaction {tx_id} does not exist.")
    services.ensure_explanation(session, ctx().scorer, tx)
    return jsonify(
        services.transaction_dict(tx, detail=True) | {"threshold": round(ctx().scorer.threshold, 4)}
    )


# ---- alerts ------------------------------------------------------------------

ALERT_SORTS = {
    "created_at": FraudAlert.created_at,
    "updated_at": FraudAlert.updated_at,
    "fraud_probability": Transaction.fraud_probability,
    "amount": Transaction.amount,
}


def _alert_conditions(args, problems, include_status=True):
    status = validation.choice_param(args, "status", validation.STATUS_CHOICES, "all", problems)
    risk = validation.choice_param(args, "risk", validation.RISK_CHOICES, "all", problems)
    start, end = validation.date_range(args, problems)
    ref = validation.parse_reference(args.get("q"), problems, allow_alert=True)
    assigned = (args.get("assigned_to") or "").strip()
    conds = []
    if include_status and status != "all":
        conds.append(FraudAlert.status == status)
    if risk != "all":
        conds.append(FraudAlert.risk_level == risk)
    if assigned == "unassigned":
        conds.append(FraudAlert.assigned_to.is_(None))
    elif assigned:
        conds.append(FraudAlert.assigned_to == assigned)
    if start:
        conds.append(FraudAlert.created_at >= start)
    if end:
        conds.append(FraudAlert.created_at < end)
    if ref:
        conds.append(FraudAlert.id == ref[1] if ref[0] == "alert" else FraudAlert.transaction_id == ref[1])
    return conds


@bp.get("/alerts")
def list_alerts():
    problems = []
    page, per_page = validation.pagination(request.args, problems)
    sort = validation.choice_param(request.args, "sort", tuple(ALERT_SORTS), "created_at", problems)
    order = validation.choice_param(request.args, "order", ("asc", "desc"), "desc", problems)
    conds = _alert_conditions(request.args, problems)
    other_conds = _alert_conditions(request.args, [], include_status=False)
    validation.raise_if(problems)

    session = db()
    base = select(FraudAlert).join(Transaction)
    total = session.scalar(select(func.count()).select_from(FraudAlert).where(*conds)) or 0
    column = ALERT_SORTS[sort]
    direction = column.asc() if order == "asc" else column.desc()
    tie = FraudAlert.id.asc() if order == "asc" else FraudAlert.id.desc()
    rows = session.scalars(
        base.where(*conds).order_by(direction, tie).limit(per_page).offset((page - 1) * per_page)
    ).all()
    counts = dict.fromkeys(STATUSES, 0)
    for status, n in session.execute(
        select(FraudAlert.status, func.count()).where(*other_conds).group_by(FraudAlert.status)
    ):
        counts[status] = int(n)
    body = page_of([services.alert_dict(a) for a in rows], total, page, per_page)
    body["status_counts"] = counts | {"all": sum(counts.values())}
    return jsonify(body)


def _get_alert(alert_id):
    alert = db().get(FraudAlert, alert_id)
    if alert is None:
        raise ApiError(404, "not_found", f"Alert {alert_id} does not exist.")
    return alert


@bp.get("/alerts/<int:alert_id>")
def get_alert(alert_id):
    alert = _get_alert(alert_id)
    services.ensure_explanation(db(), ctx().scorer, alert.transaction)
    return jsonify(services.alert_dict(alert, detail=True))


@bp.patch("/alerts/<int:alert_id>")
def update_alert(alert_id):
    try:
        body = json.loads(request.get_data() or b"null")
    except ValueError:
        raise ApiError(400, "invalid_json", "The request body must be valid JSON.") from None
    changes = validation.parse_alert_update(body)
    alert = _get_alert(alert_id)
    changed = {k: v for k, v in changes.items() if getattr(alert, k) != v}
    if changed:
        for key, value in changed.items():
            setattr(alert, key, value)
        alert.updated_at = utcnow()
        db().commit()
        log.info("updated %s: %s", services.alert_reference(alert.id), ", ".join(sorted(changed)))
    return jsonify(services.alert_dict(alert, detail=True))


# ---- metrics and statistics ----------------------------------------------------


@bp.get("/metrics")
def metrics():
    data = services.latest_metrics(db())
    if data is None:
        raise ApiError(404, "not_found", "No model metrics have been saved yet.")
    return jsonify(data)


@bp.get("/stats")
def stats():
    problems = []
    start, end = validation.date_range(request.args, problems)
    validation.raise_if(problems)
    return jsonify(services.dashboard_stats(db(), start, end))
