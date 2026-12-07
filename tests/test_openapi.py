import re

from openapi_spec_validator import validate

from quorum.openapi import build_spec


def flask_routes(app):
    routes = set()
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith("api."):
            continue
        path = re.sub(r"<(?:int:)?\w+>", "{id}", rule.rule)
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            routes.add((method.lower(), path))
    return routes


def test_spec_is_valid_openapi():
    validate(build_spec())


def test_spec_matches_the_real_routes(app):
    documented = {(m, p) for p, ops in build_spec()["paths"].items() for m in ops}
    assert documented == flask_routes(app)


def test_every_operation_has_a_summary_and_responses():
    for path, ops in build_spec()["paths"].items():
        for method, op in ops.items():
            assert op["summary"] and op["responses"], f"{method} {path}"


def test_spec_and_docs_are_served(client):
    spec = client.get("/openapi.json")
    assert spec.status_code == 200 and spec.get_json()["info"]["title"] == "Quorum API"
    docs = client.get("/docs")
    assert docs.status_code == 200 and b"/openapi.json" in docs.data and b"swagger" in docs.data.lower()


def test_example_request_in_the_docs_is_accepted(client):
    example = {
        k: v["example"]
        for k, v in build_spec()["components"]["schemas"]["ScoreRequest"]["properties"].items()
        if "example" in v
    }
    assert client.post("/score", json=example).status_code == 201
