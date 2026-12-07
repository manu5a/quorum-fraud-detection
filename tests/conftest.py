import contextlib
import os

import pytest

from ml.train import train
from quorum.app import create_app
from quorum.config import Config
from quorum.db import Base
from quorum.extensions import limiter
from quorum.seed import seed

# Tests use an in-memory SQLite database. Point TEST_DATABASE_URL at a
# PostgreSQL database to run the same tests against PostgreSQL.
TEST_DB = os.environ.get("TEST_DATABASE_URL", "sqlite://")

RISKY = {"amount": 900, "hour": 3, "distance_km": 1200, "txns_last_10min": 6, "new_device": 1, "foreign": 1}
CALM = {"amount": 20, "hour": 14, "distance_km": 3, "txns_last_10min": 0, "new_device": 0, "foreign": 0}


@pytest.fixture(scope="session")
def model_dir(tmp_path_factory):
    """A small model, trained once for the whole test run."""
    folder = tmp_path_factory.mktemp("model")
    train(folder, n_train=15_000, n_val=5_000, n_test=5_000, importance_rows=300)
    return folder


def make_config(model_dir, **overrides):
    values = dict(database_url=TEST_DB, model_dir=model_dir, rate_limit_enabled=False, log_level="WARNING")
    values.update(overrides)
    return Config(**values)


@pytest.fixture
def make_app(model_dir):
    created = []

    def build(**overrides):
        app = create_app(make_config(model_dir, **overrides))
        created.append(app)
        return app

    yield build
    for app in created:
        engine = app.extensions["quorum"].engine
        Base.metadata.drop_all(engine)
        engine.dispose()
    with contextlib.suppress(AssertionError):  # limiter was never switched on in this test
        limiter.reset()


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def risky():
    return dict(RISKY)


@pytest.fixture
def calm():
    return dict(CALM)


@pytest.fixture
def seeded(app):
    """The app with 400 simulated payments in the database."""
    q = app.extensions["quorum"]
    with q.session_factory() as session:
        seed(session, q.scorer, q.config, rows=400)
    return app
