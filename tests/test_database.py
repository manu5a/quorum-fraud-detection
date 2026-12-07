import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.exc import IntegrityError

from quorum import services
from quorum.config import normalise_db_url
from quorum.models import FraudAlert, ModelMetric, Transaction, utcnow
from quorum.seed import seed


def make_tx(**kw):
    values = dict(
        amount=10.0,
        hour=5,
        distance_km=1.0,
        txns_last_10min=0,
        new_device=False,
        foreign=False,
        fraud_probability=0.5,
        flagged=True,
        model_name="m",
        model_run_id="r",
    )
    values.update(kw)
    return Transaction(**values)


def test_the_three_tables_exist(app):
    inspector = inspect(app.extensions["quorum"].engine)
    assert {"transactions", "fraud_alerts", "model_metrics"} <= set(inspector.get_table_names())
    columns = {c["name"] for c in inspector.get_columns("transactions")}
    assert {"id", "created_at", "amount", "fraud_probability", "flagged", "explanation"} <= columns


def test_database_rejects_impossible_values(app):
    factory = app.extensions["quorum"].session_factory
    for bad in (make_tx(fraud_probability=1.5), make_tx(hour=24)):
        with factory() as s, pytest.raises(IntegrityError):
            s.add(bad)
            s.commit()


def test_alert_status_and_risk_are_constrained(app):
    factory = app.extensions["quorum"].session_factory
    with factory() as s:
        tx = make_tx()
        s.add(tx)
        s.commit()
        for kwargs in (
            {"risk_level": "High", "status": "Banana"},
            {"risk_level": "Extreme", "status": "New"},
        ):
            alert = FraudAlert(transaction_id=tx.id, **kwargs)
            s.add(alert)
            with pytest.raises(IntegrityError):
                s.commit()
            s.rollback()


def test_only_one_alert_per_transaction(app):
    with app.extensions["quorum"].session_factory() as s:
        tx = make_tx()
        s.add(tx)
        s.commit()
        s.add(FraudAlert(transaction_id=tx.id, risk_level="Low"))
        s.commit()
        s.add(FraudAlert(transaction_id=tx.id, risk_level="Low"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_timestamps_come_back_as_utc(app):
    with app.extensions["quorum"].session_factory() as s:
        when = datetime(2026, 3, 1, 12, 30, tzinfo=timezone_plus_two())
        s.add(make_tx(created_at=when))
        s.commit()
    with app.extensions["quorum"].session_factory() as s:
        stored = s.scalar(select(Transaction.created_at))
    assert stored.tzinfo is not None and stored.utcoffset() == timedelta(0)
    assert stored == datetime(2026, 3, 1, 10, 30, tzinfo=UTC)


def timezone_plus_two():
    from datetime import timezone

    return timezone(timedelta(hours=2))


def test_naive_datetimes_are_refused(app):
    with app.extensions["quorum"].session_factory() as s:
        s.add(make_tx(created_at=datetime(2026, 1, 1)))
        with pytest.raises(Exception, match="timezone-aware"):
            s.commit()


@pytest.mark.parametrize(
    "given,expected",
    [
        ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("sqlite:///x.db", "sqlite:///x.db"),
    ],
)
def test_database_urls_are_normalised(given, expected):
    assert normalise_db_url(given) == expected


def test_model_metrics_are_saved_once_per_training_run(app, model_dir):
    q = app.extensions["quorum"]
    metrics = json.loads((model_dir / "metrics.json").read_text())
    with q.session_factory() as s:
        rows = s.scalars(select(ModelMetric)).all()
        assert len(rows) == 3 and sum(r.is_selected for r in rows) == 1
        assert services.sync_metrics(s, metrics) is False  # already there
        assert s.scalar(select(func.count()).select_from(ModelMetric)) == 3


def test_seed_creates_history_and_alerts(seeded):
    with seeded.extensions["quorum"].session_factory() as s:
        txs = s.scalars(select(Transaction)).all()
        alerts = s.scalars(select(FraudAlert)).all()
    assert len(txs) == 400
    assert len(alerts) == sum(t.flagged for t in txs) > 0
    now = utcnow()
    assert all(now - timedelta(days=31) < t.created_at <= now for t in txs)
    assert all(t.created_at.hour == t.hour for t in txs)  # stamped to match the payment's hour
    assert all(t.simulated_label is not None and t.source == "simulator" for t in txs)
    assert {a.status for a in alerts} <= {"New", "Under Review", "Confirmed Fraud", "False Positive"}
    assert all(a.reason.startswith("Main factors") for a in alerts)
    assert all(a.updated_at >= a.created_at for a in alerts)
    assert all((a.assigned_to is None) == (a.status == "New") for a in alerts)


def test_seed_is_repeatable(make_app):
    totals = []
    for _ in range(2):
        app = make_app()
        q = app.extensions["quorum"]
        with q.session_factory() as s:
            # a shared PostgreSQL test database still holds the first run's rows
            s.execute(delete(FraudAlert))
            s.execute(delete(Transaction))
            s.commit()
            seed(s, q.scorer, q.config, rows=150, rng_seed=3)
            totals.append(
                (
                    s.scalar(select(func.count()).select_from(FraudAlert)),
                    round(s.scalar(select(func.sum(Transaction.amount))), 2),
                )
            )
    assert totals[0] == totals[1]


# ---- dashboard statistics ----------------------------------------------------


def test_stats_on_an_empty_database(client):
    s = client.get("/stats").get_json()
    assert s["totals"]["transactions"] == 0 and s["daily"] == [] and s["recent_alerts"] == []
    assert s["rates"] == {"suspicious_rate": None, "false_positive_rate": None, "fraud_detection_rate": None}


def test_stats_agree_with_the_database(seeded):
    s = seeded.test_client().get("/stats").get_json()
    t = s["totals"]
    assert t["transactions"] == 400
    assert sum(d["transactions"] for d in s["daily"]) == 400
    assert sum(d["suspicious"] for d in s["daily"]) == t["suspicious"]
    assert (
        t["new_alerts"] + t["under_review"] + t["confirmed_fraud"] + t["false_positives"] == t["suspicious"]
    )
    assert s["rates"]["suspicious_rate"] == pytest.approx(t["suspicious"] / 400, abs=1e-4)
    assert 0 <= s["rates"]["fraud_detection_rate"] <= 1
    assert s["model"]["name"] and len(s["recent_alerts"]) <= 8


def test_stats_respect_the_date_range(seeded):
    c = seeded.test_client()
    today = utcnow().strftime("%Y-%m-%d")
    last_week = (utcnow() - timedelta(days=6)).strftime("%Y-%m-%d")
    week = c.get(f"/stats?from={last_week}&to={today}").get_json()
    everything = c.get("/stats").get_json()
    assert 0 < week["totals"]["transactions"] < everything["totals"]["transactions"]
    assert len(week["daily"]) == 7
    assert c.get("/stats?from=2999-01-01&to=2999-01-02").get_json()["totals"]["transactions"] == 0
    assert c.get("/stats?from=bad").status_code == 422


def test_daily_series_has_no_gaps(seeded):
    days = [d["date"] for d in seeded.test_client().get("/stats").get_json()["daily"]]
    parsed = [datetime.strptime(d, "%Y-%m-%d") for d in days]
    assert all(b - a == timedelta(days=1) for a, b in zip(parsed, parsed[1:], strict=False))
