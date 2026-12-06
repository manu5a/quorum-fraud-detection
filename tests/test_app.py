from ml.app import app

NORMAL = {"amount": 20, "hour": 14, "distance_km": 3, "txns_last_10min": 0, "new_device": 0, "foreign": 0}
RISKY = {"amount": 900, "hour": 3, "distance_km": 1200, "txns_last_10min": 6, "new_device": 1, "foreign": 1}


def score(body):
    return app.test_client().post("/score", json=body)


def test_risky_scores_higher_than_normal():
    assert score(RISKY).json["fraud_probability"] > score(NORMAL).json["fraud_probability"]
    assert score(RISKY).json["flagged"] is True
    assert score(NORMAL).json["flagged"] is False


def test_missing_field_is_rejected():
    res = score({"amount": 20})
    assert res.status_code == 400
    assert "hour" in res.json["fields"]


def test_non_json_is_rejected():
    assert app.test_client().post("/score", data="x").status_code == 400
