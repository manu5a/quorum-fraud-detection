"""All settings come from environment variables, so nothing secret lives in code."""

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def normalise_db_url(url):
    """Hosting services hand out postgres:// URLs. SQLAlchemy wants a driver name."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _bool(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Config:
    database_url: str = "sqlite:///quorum.db"
    model_dir: Path = ROOT / "ml" / "artifacts"
    log_level: str = "INFO"
    rate_limit_enabled: bool = True
    rate_limit_default: str = "300 per minute"
    rate_limit_score: str = "120 per minute"
    trust_proxy: bool = False
    seed_rows: int = 2000
    investigators: list = field(default_factory=lambda: ["Aisha Khan", "Liam Murphy", "Priya Nair"])

    def __post_init__(self):
        self.database_url = normalise_db_url(self.database_url)
        self.model_dir = Path(self.model_dir)

    @classmethod
    def from_env(cls):
        env = os.environ.get
        defaults = cls()
        return cls(
            database_url=env("DATABASE_URL", defaults.database_url),
            model_dir=env("MODEL_DIR", str(defaults.model_dir)),
            log_level=env("LOG_LEVEL", defaults.log_level).upper(),
            rate_limit_enabled=_bool(env("RATE_LIMIT_ENABLED", "true")),
            rate_limit_default=env("RATE_LIMIT_DEFAULT", defaults.rate_limit_default),
            rate_limit_score=env("RATE_LIMIT_SCORE", defaults.rate_limit_score),
            trust_proxy=_bool(env("TRUST_PROXY", "false")),
            seed_rows=int(env("SEED_ROWS", defaults.seed_rows)),
            investigators=[
                n.strip()
                for n in env("INVESTIGATORS", ",".join(defaults.investigators)).split(",")
                if n.strip()
            ],
        )
