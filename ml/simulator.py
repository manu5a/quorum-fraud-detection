"""Generates synthetic card transactions. No real customer data is used."""

import random

FEATURES = ["amount", "hour", "distance_km", "txns_last_10min", "new_device", "foreign"]


def make_transaction(rng: random.Random, fraud_rate: float = 0.02) -> dict:
    fraud = rng.random() < fraud_rate
    # Some fraud looks normal and some normal activity looks odd, so the
    # classes overlap and the model cannot be perfect.
    risky = rng.random() < (0.75 if fraud else 0.03)
    return {
        "amount": round(rng.lognormvariate(5.0 if risky else 3.3, 1.0), 2),
        "hour": rng.randint(0, 5) if risky and rng.random() < 0.5 else rng.randint(0, 23),
        "distance_km": round(rng.expovariate(1 / (400 if risky else 15)), 1),
        "txns_last_10min": rng.randint(2, 8) if risky else rng.choice([0, 0, 0, 1, 1, 2, 3]),
        "new_device": int(rng.random() < (0.6 if risky else 0.04)),
        "foreign": int(rng.random() < (0.5 if risky else 0.05)),
        "is_fraud": int(fraud),
    }


def generate(n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    return [make_transaction(rng) for _ in range(n)]
