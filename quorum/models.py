"""Database tables: transactions, fraud_alerts and model_metrics."""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from quorum.db import Base

STATUSES = ("New", "Under Review", "Confirmed Fraud", "False Positive")
RISK_LEVELS = ("Low", "Medium", "High")


def utcnow():
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    """Always stores UTC and always returns timezone-aware UTC datetimes,
    so SQLite and PostgreSQL behave the same."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Use timezone-aware datetimes")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("fraud_probability >= 0 AND fraud_probability <= 1", name="ck_prob_range"),
        CheckConstraint("hour >= 0 AND hour <= 23", name="ck_hour_range"),
        Index("ix_transactions_created_at", "created_at"),
        Index("ix_transactions_flagged", "flagged"),
        Index("ix_transactions_fraud_probability", "fraud_probability"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    amount: Mapped[float] = mapped_column(Float)
    hour: Mapped[int] = mapped_column(Integer)
    distance_km: Mapped[float] = mapped_column(Float)
    txns_last_10min: Mapped[int] = mapped_column(Integer)
    new_device: Mapped[bool] = mapped_column(Boolean)
    foreign: Mapped[bool] = mapped_column(Boolean)
    fraud_probability: Mapped[float] = mapped_column(Float)
    flagged: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(16), default="manual")
    # Only simulated payments have a known answer. Real ones would not.
    simulated_label: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    model_name: Mapped[str] = mapped_column(String(40))
    model_run_id: Mapped[str] = mapped_column(String(32))
    explanation: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    alert: Mapped["FraudAlert | None"] = relationship(back_populates="transaction", uselist=False)


class FraudAlert(Base):
    __tablename__ = "fraud_alerts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('New','Under Review','Confirmed Fraud','False Positive')", name="ck_alert_status"
        ),
        CheckConstraint("risk_level IN ('Low','Medium','High')", name="ck_alert_risk"),
        Index("ix_fraud_alerts_status", "status"),
        Index("ix_fraud_alerts_risk_level", "risk_level"),
        Index("ix_fraud_alerts_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), unique=True
    )
    risk_level: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default="New")
    reason: Mapped[str] = mapped_column(Text, default="")
    assigned_to: Mapped[str | None] = mapped_column(String(60), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    transaction: Mapped[Transaction] = relationship(back_populates="alert")


class ModelMetric(Base):
    __tablename__ = "model_metrics"
    __table_args__ = (Index("ix_model_metrics_run_id", "run_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32))
    model_name: Mapped[str] = mapped_column(String(40))
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    threshold: Mapped[float] = mapped_column(Float)
    precision_score: Mapped[float] = mapped_column(Float)
    recall_score: Mapped[float] = mapped_column(Float)
    f1_score: Mapped[float] = mapped_column(Float)
    roc_auc: Mapped[float] = mapped_column(Float)
    pr_auc: Mapped[float] = mapped_column(Float)
    tn: Mapped[int] = mapped_column(Integer)
    fp: Mapped[int] = mapped_column(Integer)
    fn: Mapped[int] = mapped_column(Integer)
    tp: Mapped[int] = mapped_column(Integer)
    trained_at: Mapped[datetime] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # curves, validation score and (for the selected model) feature importance
    details: Mapped[dict] = mapped_column(JSON)
