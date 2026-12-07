import pytest

from quorum.models import FraudAlert, Transaction


def counts(app):
    with app.extensions["quorum"].session_factory() as s:
        return s.query(Transaction).count(), s.query(FraudAlert).count()


def test_risky_payment_is_flagged_and_opens_an_alert(client, app, risky):
    r = client.post("/score", json=risky)
    assert r.status_code == 201
    body = r.get_json()
    assert body["flagged"] is True
    assert body["fraud_probability"] >= body["threshold"]
    assert body["risk_level"] in ("Low", "Medium", "High")
    assert body["alert_id"] and body["reason"].startswith("Main factors:")
    assert body["reference"] == f"TXN-{body['transaction_id']:06d}"
    assert counts(app) == (1, 1)


def test_calm_payment_is_allowed_and_opens_no_alert(client, app, calm):
    body = client.post("/score", json=calm).get_json()
    assert body["flagged"] is False
    assert body["alert_id"] is None and body["risk_level"] is None and body["reason"] is None
    assert counts(app) == (1, 0)


def test_every_scored_transaction_is_stored_with_a_timestamp(client, app, calm):
    client.post("/score", json=calm)
    client.post("/score", json=calm)
    with app.extensions["quorum"].session_factory() as s:
        rows = s.query(Transaction).order_by(Transaction.id).all()
    assert len(rows) == 2
    assert all(r.created_at.tzinfo is not None for r in rows)
    assert rows[0].created_at <= rows[1].created_at
    assert rows[0].model_name and rows[0].explanation is not None


def test_response_explains_the_score(client, risky):
    explanation = client.post("/score", json=risky).get_json()["explanation"]
    assert len(explanation["contributions"]) == 6
    assert any(c["contribution"] > 0 for c in explanation["contributions"])


def test_simulated_payments_keep_their_known_label(client, app, calm):
    client.post("/score", json={**calm, "source": "simulator", "label": 0})
    client.post("/score", json=calm)
    with app.extensions["quorum"].session_factory() as s:
        first, second = s.query(Transaction).order_by(Transaction.id).all()
    assert (first.source, first.simulated_label) == ("simulator", False)
    assert (second.source, second.simulated_label) == ("manual", None)


def test_whole_numbers_sent_as_floats_and_booleans_are_accepted(client, calm):
    r = client.post("/score", json={**calm, "hour": 14.0, "new_device": True, "foreign": False})
    assert r.status_code == 201


BAD = [
    ("amount", None, "required"),
    ("amount", "900", "Must be a number"),
    ("amount", True, "Must be a number"),
    ("amount", 0, "between"),
    ("amount", -5, "between"),
    ("amount", 10**9, "between"),
    ("amount", float("inf"), "Must be a number"),
    ("hour", 24, "between"),
    ("hour", -1, "between"),
    ("hour", 3.5, "whole number"),
    ("distance_km", -1, "between"),
    ("distance_km", 50_000, "between"),
    ("txns_last_10min", 101, "between"),
    ("txns_last_10min", 2.5, "whole number"),
    ("new_device", 2, "0, 1, true or false"),
    ("foreign", "yes", "0, 1, true or false"),
    ("source", "hacker", "Must be one of"),
    ("label", 5, "Must be 0, 1"),
]


@pytest.mark.parametrize("field,value,message", BAD)
def test_invalid_input_is_rejected_with_a_clear_message(client, app, calm, field, value, message):
    payload = {**calm, field: value}
    if value is None:
        payload.pop(field)
    r = client.post("/score", json=payload)
    assert r.status_code == 422
    error = r.get_json()["error"]
    assert error["code"] == "validation_error"
    assert any(d["field"] == field and message in d["message"] for d in error["details"])
    assert counts(app) == (0, 0)  # nothing is stored for a bad request


def test_all_problems_are_reported_together(client):
    r = client.post("/score", json={"amount": -1})
    fields = {d["field"] for d in r.get_json()["error"]["details"]}
    assert fields == {"amount", "hour", "distance_km", "txns_last_10min", "new_device", "foreign"}


@pytest.mark.parametrize("body", ["not json", "{", ""])
def test_malformed_json_is_a_400(client, body):
    r = client.post("/score", data=body, content_type="application/json")
    assert r.status_code in (400, 422)
    assert r.get_json()["error"]["code"] in ("invalid_json", "validation_error")


@pytest.mark.parametrize("body", ["[]", "42", '"text"', "null"])
def test_valid_json_that_is_not_an_object_is_a_422(client, body):
    r = client.post("/score", data=body, content_type="application/json")
    assert r.status_code == 422


def test_score_only_accepts_post(client):
    assert client.get("/score").status_code == 405
