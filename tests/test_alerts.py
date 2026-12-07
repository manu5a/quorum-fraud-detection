import time

import pytest

from quorum.services import risk_cutoffs, risk_level


def get(client, url, status=200):
    r = client.get(url)
    assert r.status_code == status, r.get_json()
    return r.get_json()


def patch(client, alert_id, body, status=200):
    r = client.patch(f"/alerts/{alert_id}", json=body)
    assert r.status_code == status, r.get_json()
    return r.get_json()


@pytest.fixture
def alert_id(client, risky):
    return client.post("/score", json=risky).get_json()["alert_id"]


def test_new_alerts_start_as_new_and_unassigned(client, alert_id):
    a = get(client, f"/alerts/{alert_id}")
    assert (a["status"], a["assigned_to"], a["notes"]) == ("New", None, "")
    assert a["reason"] and a["transaction"]["flagged"]


def test_list_filters_and_counts(seeded):
    c = seeded.test_client()
    everything = get(c, "/alerts?per_page=100")
    counts = everything["status_counts"]
    assert (
        counts["all"]
        == everything["total"]
        == sum(counts[s] for s in ("New", "Under Review", "Confirmed Fraud", "False Positive"))
    )
    for status in ("New", "Under Review", "Confirmed Fraud", "False Positive"):
        body = get(c, f"/alerts?status={status.replace(' ', '%20')}&per_page=100")
        assert body["total"] == counts[status] and all(a["status"] == status for a in body["items"])
    high = get(c, "/alerts?risk=High&per_page=100")
    assert high["total"] > 0 and all(a["risk_level"] == "High" for a in high["items"])


def test_filter_by_assignee(seeded, risky):
    c = seeded.test_client()
    c.post("/score", json=risky)  # a brand-new alert is always unassigned
    nobody = get(c, "/alerts?assigned_to=unassigned&per_page=100")
    assert nobody["total"] > 0 and all(a["assigned_to"] is None for a in nobody["items"])
    named = get(c, "/alerts?assigned_to=Aisha%20Khan&per_page=100")
    assert all(a["assigned_to"] == "Aisha Khan" for a in named["items"])


def test_search_by_alert_or_transaction_id(seeded):
    c = seeded.test_client()
    first = get(c, "/alerts?per_page=1&sort=created_at&order=asc")["items"][0]
    assert [a["id"] for a in get(c, f"/alerts?q={first['reference']}")["items"]] == [first["id"]]
    assert [a["id"] for a in get(c, f"/alerts?q={first['transaction_id']}")["items"]] == [first["id"]]


def test_sort_by_probability(seeded):
    scores = [
        a["fraud_probability"]
        for a in get(seeded.test_client(), "/alerts?sort=fraud_probability&order=desc&per_page=50")["items"]
    ]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("status", ["New", "Under Review", "Confirmed Fraud", "False Positive"])
def test_every_status_can_be_set(client, alert_id, status):
    assert patch(client, alert_id, {"status": status})["status"] == status


def test_notes_and_assignment(client, alert_id):
    a = patch(client, alert_id, {"notes": "Called the customer.", "assigned_to": "  Priya Nair "})
    assert a["notes"] == "Called the customer." and a["assigned_to"] == "Priya Nair"
    assert patch(client, alert_id, {"assigned_to": None})["assigned_to"] is None
    assert patch(client, alert_id, {"assigned_to": "   "})["assigned_to"] is None


def test_updated_at_moves_only_when_something_changes(client, alert_id):
    before = get(client, f"/alerts/{alert_id}")
    time.sleep(0.01)
    same = patch(client, alert_id, {"status": "New"})
    assert same["updated_at"] == before["updated_at"]
    changed = patch(client, alert_id, {"status": "Under Review"})
    assert changed["updated_at"] > before["updated_at"]
    assert changed["created_at"] == before["created_at"]


@pytest.mark.parametrize(
    "body,field",
    [
        ({"status": "Done"}, "status"),
        ({"status": 3}, "status"),
        ({"notes": "x" * 2001}, "notes"),
        ({"notes": 5}, "notes"),
        ({"assigned_to": "x" * 61}, "assigned_to"),
        ({"assigned_to": 5}, "assigned_to"),
        ({"risk_level": "Low"}, "risk_level"),
        ({"reason": "edited"}, "reason"),
        ({}, "body"),
    ],
)
def test_invalid_updates_are_rejected_and_change_nothing(client, alert_id, body, field):
    before = get(client, f"/alerts/{alert_id}")
    r = client.patch(f"/alerts/{alert_id}", json=body)
    assert r.status_code == 422
    assert any(d["field"] == field for d in r.get_json()["error"]["details"])
    assert get(client, f"/alerts/{alert_id}") == before


def test_update_with_broken_json_is_a_400(client, alert_id):
    r = client.patch(f"/alerts/{alert_id}", data="{oops", content_type="application/json")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "invalid_json"


def test_missing_alert_is_a_404(client):
    assert get(client, "/alerts/999", status=404)["error"]["code"] == "not_found"
    assert client.patch("/alerts/999", json={"status": "New"}).status_code == 404


def test_investigators_come_from_config(make_app):
    app = make_app(investigators=["Ana", "Ben"])
    assert get(app.test_client(), "/investigators")["items"] == ["Ana", "Ben"]


# ---- risk levels: measured against the alert line --------------------------


@pytest.mark.parametrize(
    "p,expected",
    [
        (0.00, None),
        (0.05, None),
        (0.0584, "Low"),
        (0.10, "Low"),
        (0.12, "Medium"),
        (0.20, "Medium"),
        (0.2336, "High"),
        (0.9, "High"),
    ],
)
def test_risk_levels_for_a_low_alert_line(p, expected):
    assert risk_level(p, 0.0584) == expected


def test_risk_levels_for_a_high_alert_line():
    # with a line of 0.18: Low up to 0.36, Medium up to 0.72, High above
    assert [risk_level(p, 0.18) for p in (0.17, 0.18, 0.40, 0.75)] == [None, "Low", "Medium", "High"]


@pytest.mark.parametrize("threshold", [0.001, 0.05, 0.18, 0.4, 0.6, 0.95])
def test_risk_bands_are_always_in_order(threshold):
    medium, high = risk_cutoffs(threshold)
    assert threshold <= medium <= high
