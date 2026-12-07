"""Builds the Flask app.

Run with:  gunicorn "quorum.app:create_app()"
or, for development:  flask --app quorum.app run
"""

import json
import logging
import time
import uuid
from types import SimpleNamespace

from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from ml.scorer import Scorer
from quorum import api, services
from quorum.config import ROOT, Config
from quorum.db import Base, make_engine, make_session_factory
from quorum.errors import ApiError, error_response
from quorum.extensions import limiter
from quorum.openapi import DOCS_HTML, build_spec

log = logging.getLogger("quorum")
WEB = ROOT / "web"
API_PREFIXES = (
    "/score",
    "/transactions",
    "/alerts",
    "/metrics",
    "/stats",
    "/health",
    "/investigators",
    "/openapi.json",
)
ERROR_CODES = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "rate_limited",
}
PAGES = {
    "/": "dashboard.html",
    "/live": "live.html",
    "/history": "history.html",
    "/fraud-alerts": "alerts.html",
    "/model": "model.html",
}


def create_app(config=None):
    cfg = config or Config.from_env()
    logging.basicConfig(level=cfg.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("quorum").setLevel(cfg.log_level)

    app = Flask(__name__, static_folder=str(WEB / "static"), static_url_path="/static")
    app.json.sort_keys = False
    app.config.update(
        RATELIMIT_ENABLED=cfg.rate_limit_enabled,
        RATELIMIT_STORAGE_URI="memory://",
        RATELIMIT_HEADERS_ENABLED=True,
        RATE_LIMIT_DEFAULT=cfg.rate_limit_default,
        RATE_LIMIT_SCORE=cfg.rate_limit_score,
    )
    if cfg.trust_proxy:  # behind a host's load balancer, so the real client IP is in X-Forwarded-For
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    engine = make_engine(cfg.database_url)
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    scorer = Scorer(cfg.model_dir)
    metrics_file = cfg.model_dir / "metrics.json"
    if metrics_file.exists():
        with factory() as session:
            services.sync_metrics(session, json.loads(metrics_file.read_text()))
    app.extensions["quorum"] = SimpleNamespace(
        config=cfg, engine=engine, session_factory=factory, scorer=scorer
    )

    limiter.init_app(app)
    app.register_blueprint(api.bp)
    register_pages(app)
    register_hooks(app)
    register_errors(app)
    log.info("Quorum ready: model=%s database=%s", scorer.name, engine.dialect.name)
    return app


def register_pages(app):
    def page(filename):
        return lambda: send_from_directory(WEB, filename)

    for path, filename in PAGES.items():
        app.add_url_rule(path, endpoint=filename, view_func=page(filename))
    app.add_url_rule(
        "/history/<int:tx_id>",
        endpoint="transaction_page",
        view_func=lambda tx_id: send_from_directory(WEB, "transaction.html"),
    )
    app.add_url_rule("/openapi.json", endpoint="openapi", view_func=lambda: jsonify(build_spec()))
    app.add_url_rule(
        "/docs",
        endpoint="docs",
        view_func=lambda: (DOCS_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}),
    )


def register_hooks(app):
    @app.before_request
    def start_timer():
        g.started = time.perf_counter()
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]

    @app.after_request
    def log_request(response):
        response.headers["X-Request-ID"] = g.get("request_id", "-")
        if not request.path.startswith("/static"):
            ms = (time.perf_counter() - g.get("started", time.perf_counter())) * 1000
            level = logging.DEBUG if request.path == "/health" else logging.INFO
            log.log(
                level,
                "%s %s -> %s %.0fms rid=%s",
                request.method,
                request.path,
                response.status_code,
                ms,
                g.get("request_id"),
            )
        return response

    @app.teardown_appcontext
    def close_session(_exc):
        session = g.pop("db", None)
        if session is not None:
            session.close()


def register_errors(app):
    def wants_json():
        return request.path.startswith(API_PREFIXES)

    def html_error(status, title):
        body = f'<!DOCTYPE html><meta charset="utf-8"><title>{title}</title><body style="font:16px system-ui;margin:3rem"><h1>{title}</h1><p><a href="/">Back to the dashboard</a></p>'
        return body, status

    @app.errorhandler(ApiError)
    def api_error(e):
        return error_response(e.status, e.code, e.message, e.details)

    @app.errorhandler(HTTPException)
    def http_error(e):
        status = e.code or 500
        if wants_json():
            message = e.description
            if status == 429:
                message = f"Too many requests. Limit: {e.description}."
            return error_response(status, ERROR_CODES.get(status, "http_error"), message)
        return html_error(status, "Page not found" if status == 404 else e.name)

    @app.errorhandler(Exception)
    def unexpected(e):
        log.exception("unhandled error on %s %s", request.method, request.path)
        if wants_json():
            return error_response(500, "internal_error", "Something went wrong on our side.")
        return html_error(500, "Something went wrong")
