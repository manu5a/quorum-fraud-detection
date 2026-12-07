import pytest

from quorum import api as api_module
from quorum import services


def test_unknown_api_paths_get_a_json_404(client):
    r = client.get("/transactions/abc")
    assert r.status_code == 404 and r.get_json()["error"]["code"] == "not_found"


def test_wrong_method_gets_a_json_405(client):
    r = client.delete("/transactions")
    assert r.status_code == 405
    assert r.get_json()["error"] == {
        "code": "method_not_allowed",
        "message": r.get_json()["error"]["message"],
        "status": 405,
    }


def test_unknown_pages_get_a_friendly_html_404(client):
    r = client.get("/no-such-page")
    assert r.status_code == 404 and r.mimetype == "text/html" and b"Page not found" in r.data


def test_every_response_carries_a_request_id(client):
    assert client.get("/health").headers["X-Request-ID"]
    assert client.get("/health", headers={"X-Request-ID": "abc123"}).headers["X-Request-ID"] == "abc123"


def test_rate_limit_returns_429_in_the_standard_format(make_app, calm):
    client = make_app(rate_limit_enabled=True, rate_limit_score="2 per minute").test_client()
    codes = [client.post("/score", json=calm).status_code for _ in range(3)]
    assert codes == [201, 201, 429]
    last = client.post("/score", json=calm)
    assert last.get_json()["error"]["code"] == "rate_limited"
    assert "Retry-After" in last.headers


def test_health_is_never_rate_limited(make_app):
    client = make_app(rate_limit_enabled=True, rate_limit_default="1 per minute").test_client()
    assert all(client.get("/health").status_code == 200 for _ in range(5))
    assert client.get("/investigators").status_code == 200
    assert client.get("/investigators").status_code == 429


def test_unexpected_errors_hide_the_details(client, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret database password")

    monkeypatch.setattr(services, "dashboard_stats", boom)
    client.application.config["PROPAGATE_EXCEPTIONS"] = False
    r = client.get("/stats")
    assert r.status_code == 500
    assert r.get_json()["error"]["code"] == "internal_error"
    assert "secret" not in r.get_data(as_text=True)


def test_health_reports_a_database_problem(client, monkeypatch):
    class Broken:
        def execute(self, *_):
            raise RuntimeError("db down")

    monkeypatch.setattr(api_module, "db", lambda: Broken())
    r = client.get("/health")
    assert r.status_code == 503
    assert r.get_json()["status"] == "degraded" and r.get_json()["database"] == "unavailable"


def test_health_when_everything_works(client):
    body = client.get("/health").get_json()
    assert body["status"] == "ok" and body["database"] == "ok" and body["model"]


@pytest.mark.parametrize("path", ["/", "/live", "/history", "/fraud-alerts", "/model"])
def test_pages_are_not_json_errors(client, path):
    assert client.get(path).status_code == 200
