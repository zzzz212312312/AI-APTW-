from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

RUN_STATUSES = ("PENDING", "RUNNING", "SUCCESS", "FAILED", "ABORTED")


class Project(Base):
    __tablename__ = "project"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    environments: Mapped[list["Environment"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    scenarios: Mapped[list["Scenario"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Environment(Base):
    __tablename__ = "environment"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(50))
    base_url: Mapped[str] = mapped_column(String(500))
    headers_enc: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="environments")


class Scenario(Base):
    __tablename__ = "scenario"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("project.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    jmx_path: Mapped[str] = mapped_column(String(500))
    params_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="scenarios")


class TestRun(Base):
    __tablename__ = "test_run"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCESS', 'FAILED', 'ABORTED')",
            name="ck_test_run_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str | None] = mapped_column(String(100))
    scenario_id: Mapped[int] = mapped_column(
        ForeignKey("scenario.id"), index=True
    )
    env_id: Mapped[int] = mapped_column(ForeignKey("environment.id"))
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    trigger_type: Mapped[str] = mapped_column(String(20), default="manual")
    params_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    baseline_id: Mapped[int | None] = mapped_column()
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Baseline(Base):
    __tablename__ = "baseline"
    __table_args__ = (
        UniqueConstraint(
            "scenario_id", "env_id", "name", name="uq_baseline_scenario_env_name"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scenario_id: Mapped[int] = mapped_column(
        ForeignKey("scenario.id", ondelete="CASCADE"), index=True
    )
    env_id: Mapped[int] = mapped_column(
        ForeignKey("environment.id"), index=True
    )
    run_id: Mapped[str] = mapped_column(
        ForeignKey("test_run.run_id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    snapshot_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AlertRule(Base):
    __tablename__ = "alert_rule"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    scenario_id: Mapped[int | None] = mapped_column(
        ForeignKey("scenario.id", ondelete="CASCADE")
    )
    min_level: Mapped[str] = mapped_column(String(10), default="WARN")
    channel: Mapped[str] = mapped_column(String(20), default="feishu")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AlertEvent(Base):
    __tablename__ = "alert_event"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_alert_event_dedupe_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # 基础设施告警没有规则与压测任务，两列均可空
    rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("alert_rule.id", ondelete="CASCADE")
    )
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("test_run.run_id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(10), default="gate")
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    level: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RunSummary(Base):
    __tablename__ = "run_summary"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("test_run.run_id", ondelete="CASCADE"), unique=True
    )
    tps_avg: Mapped[float | None] = mapped_column(Numeric(12, 2))
    rt_avg: Mapped[float | None] = mapped_column(Numeric(12, 2))
    rt_p50: Mapped[float | None] = mapped_column(Numeric(12, 2))
    rt_p90: Mapped[float | None] = mapped_column(Numeric(12, 2))
    rt_p95: Mapped[float | None] = mapped_column(Numeric(12, 2))
    rt_p99: Mapped[float | None] = mapped_column(Numeric(12, 2))
    error_rate: Mapped[float | None] = mapped_column(Numeric(6, 4))
    total_samples: Mapped[int | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
