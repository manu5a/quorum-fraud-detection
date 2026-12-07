import pytest

from quorum.models import Transaction


def get(client, url, status=200):
    r = client.get(url)
    assert r.status_code == status, r.get_json()
    return r.get_json()


def test_pagination_numbers_add_up(seeded):
    c = seeded.test_client()
    first = get(c, "/transactions?per_page=30&page=1")
    assert first["total"] == 400 and first["pages"] == 14 and len(first["items"]) == 30
    last = get(c, "/transactions?per_page=30&page=14")
    assert len(last["items"]) == 400 - 13 * 30
    ids = [t["id"] for p in range(1, 15) for t in get(c, f"/transactions?per_page=30&page={p}")["items"]]
    assert len(ids) == len(set(ids)) == 400  # no row twice, none missing


def test_page_past_the_end_is_empty_not_an_error(seeded):
    body = get(seeded.test_client(), "/transactions?page=999")
    assert body["items"] == [] and body["total"] == 400


def test_filter_legitimate_and_suspicious(seeded):
    c = seeded.test_client()
    sus = get(c, "/transactions?result=suspicious&per_page=100")
    ok = get(c, "/transactions?result=legitimate&per_page=1")
    assert sus["total"] > 0 and all(t["flagged"] and t["alert"] for t in sus["items"])
    assert sus["total"] + ok["total"] == 400


def test_amount_filters(seeded):
    c = seeded.test_client()
    body = get(c, "/transactions?min_amount=100&max_amount=300&per_page=100")
    assert body["total"] > 0 and all(100 <= t["amount"] <= 300 for t in body["items"])


def test_sort_by_probability_and_amount(seeded):
    c = seeded.test_client()
    scores = [
        t["fraud_probability"]
        for t in get(c, "/transactions?sort=fraud_probability&order=desc&per_page=50")["items"]
    ]
    assert scores == sorted(scores, reverse=True)
    amounts = [t["amount"] for t in get(c, "/transactions?sort=amount&order=asc&per_page=50")["items"]]
    assert amounts == sorted(amounts)


def test_default_order_is_newest_first(seeded):
    times = [t["created_at"] for t in get(seeded.test_client(), "/transactions?per_page=50")["items"]]
    assert times == sorted(times, reverse=True)


@pytest.mark.parametrize("q", ["7", "TXN-7", "TXN-000007", "txn000007", " 7 "])
def test_search_by_id_accepts_several_formats(seeded, q):
    body = get(seeded.test_client(), f"/transactions?q={q}")
    assert [t["id"] for t in body["items"]] == [7]


def test_search_for_a_missing_id_returns_nothing(seeded):
    assert get(seeded.test_client(), "/transactions?q=99999")["total"] == 0


def test_date_filters(seeded):
    c = seeded.test_client()
    assert get(c, "/transactions?from=2999-01-01")["total"] == 0
    assert get(c, "/transactions?to=2000-01-01")["total"] == 0
    assert get(c, "/transactions?from=2000-01-01&to=2999-01-01")["total"] == 400


@pytest.mark.parametrize(
    "query,field",
    [
        ("page=0", "page"),
        ("page=abc", "page"),
        ("per_page=101", "per_page"),
        ("sort=hacker", "sort"),
        ("order=sideways", "order"),
        ("result=maybe", "result"),
        ("min_amount=-1", "min_amount"),
        ("max_amount=abc", "max_amount"),
        ("q=hello", "q"),
        ("from=yesterday", "from"),
        ("from=2026-02-01&to=2026-01-01", "from"),
    ],
)
def test_bad_query_values_are_a_422(client, query, field):
    body = get(client, f"/transactions?{query}", status=422)
    assert any(d["field"] == field for d in body["error"]["details"])


def test_transaction_detail(client, risky):
    tid = client.post("/score", json=risky).get_json()["transaction_id"]
    body = get(client, f"/transactions/{tid}")
    assert body["reference"] == f"TXN-{tid:06d}" and body["flagged"] is True
    assert body["alert"]["status"] == "New"
    assert len(body["explanation"]["contributions"]) == 6
    assert 0 < body["threshold"] < 1


def test_missing_transaction_is_a_404(client):
    body = get(client, "/transactions/424242", status=404)
    assert body["error"]["code"] == "not_found"


def test_history_is_explained_the_first_time_it_is_opened(seeded):
    q = seeded.extensions["quorum"]
    with q.session_factory() as s:
        tx = s.query(Transaction).filter(Transaction.flagged.is_(False)).first()
        tid = tx.id
        assert tx.explanation is None
    body = get(seeded.test_client(), f"/transactions/{tid}")
    assert body["explanation"] is not None
    with q.session_factory() as s:
        assert s.get(Transaction, tid).explanation is not None  # and it was saved
