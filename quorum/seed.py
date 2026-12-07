"""Fills an empty database with a month of simulated history, so the pages have something to show.

python -m quorum.seed              # add rows
python -m quorum.seed --if-empty   # only when there are no transactions yet
python -m quorum.seed --rows 5000
"""

import argparse
import logging
import random
from datetime import timedelta

from sqlalchemy import func, select

from ml.scorer import Scorer
from ml.simulator import make_transaction
from quorum import services
from quorum.config import Config
from quorum.db import Base, make_engine, make_session_factory
from quorum.models import FraudAlert, Transaction, utcnow

log = logging.getLogger("quorum.seed")
DAYS = 30


def _status_for(rng, truth, age_days):
    """Old alerts have been worked on. New ones have not."""
    if age_days < 1:
        return "New" if rng.random() < 0.8 else "Under Review"
    if rng.random() < 0.1:
        return "Under Review"
    if truth:
        return "Confirmed Fraud" if rng.random() < 0.9 else "False Positive"
    return "False Positive" if rng.random() < 0.9 else "Confirmed Fraud"


NOTES = {
    "Confirmed Fraud": "Cardholder did not make this payment. Card blocked and replacement sent.",
    "False Positive": "Cardholder confirmed the payment. No action needed.",
}


def seed(session, scorer, config, rows=None, rng_seed=7):
    rows = rows or config.seed_rows
    rng = random.Random(rng_seed)
    now = utcnow()
    raw = [make_transaction(rng) for _ in range(rows)]

    # The payment's hour of day matches the time it is stamped with. If that
    # time is still in the future today, we pick another day.
    stamps = []
    for r in raw:
        when = None
        for _ in range(30):
            candidate = (now - timedelta(days=rng.randint(0, DAYS - 1))).replace(
                hour=r["hour"], minute=rng.randint(0, 59), second=rng.randint(0, 59), microsecond=0
            )
            if candidate <= now:
                when = candidate
                break
        stamps.append(
            when or (now - timedelta(days=1)).replace(hour=r["hour"], minute=0, second=0, microsecond=0)
        )

    probs = scorer.probabilities(raw)
    flagged_idx = [i for i, p in enumerate(probs) if p >= scorer.threshold]
    flagged_explained = scorer.explain([raw[i] for i in flagged_idx]) if flagged_idx else []
    explanations = dict(zip(flagged_idx, flagged_explained, strict=True))

    transactions, alerts = [], []
    for i, (r, when, p) in enumerate(zip(raw, stamps, probs, strict=True)):
        tx = Transaction(
            created_at=when,
            amount=r["amount"],
            hour=r["hour"],
            distance_km=r["distance_km"],
            txns_last_10min=r["txns_last_10min"],
            new_device=bool(r["new_device"]),
            foreign=bool(r["foreign"]),
            fraud_probability=float(p),
            flagged=i in explanations,
            source="simulator",
            simulated_label=bool(r["is_fraud"]),
            model_name=scorer.name,
            model_run_id=scorer.run_id,
            explanation=explanations.get(i),
        )
        transactions.append(tx)
        if tx.flagged:
            alert = services.build_alert(tx, float(p), scorer.threshold, explanations[i], when)
            age = (now - when).total_seconds() / 86400
            alert.status = _status_for(rng, r["is_fraud"], age)
            if alert.status != "New":
                alert.assigned_to = rng.choice(config.investigators)
                alert.updated_at = min(now, when + timedelta(hours=rng.randint(1, 36)))
            if alert.status in NOTES:
                alert.notes = NOTES[alert.status]
            alerts.append(alert)
    session.add_all(transactions)
    session.add_all(alerts)
    session.commit()
    log.info("seeded %d transactions and %d alerts", len(transactions), len(alerts))
    return len(transactions), len(alerts)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--rows", type=int, help="how many transactions to create")
    parser.add_argument("--if-empty", action="store_true", help="do nothing if transactions already exist")
    args = parser.parse_args()
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    config = Config.from_env()
    engine = make_engine(config.database_url)
    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as session:
        if args.if_empty and session.scalar(select(func.count()).select_from(Transaction)):
            log.info("database already has transactions, skipping seed")
            return
        seed(session, Scorer(config.model_dir), config, args.rows)
        alerts = session.scalar(select(func.count()).select_from(FraudAlert))
        log.info("database now holds %d alerts", alerts)


if __name__ == "__main__":
    main()
