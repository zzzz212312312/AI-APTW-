"""新增告警规则与告警事件表

Revision ID: 0004_alert
Revises: 0003_baseline
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_alert"
down_revision: Union[str, None] = "0003_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "alert_rule",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "scenario_id",
            sa.Integer(),
            sa.ForeignKey("scenario.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("min_level", sa.String(length=10), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.create_table(
        "alert_event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "rule_id",
            sa.Integer(),
            sa.ForeignKey("alert_rule.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "run_id",
            sa.String(length=64),
            sa.ForeignKey("test_run.run_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("level", sa.String(length=10), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("rule_id", "run_id", name="uq_alert_event_rule_run"),
    )
    op.create_index("ix_alert_event_run_id", "alert_event", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_alert_event_run_id", table_name="alert_event")
    op.drop_table("alert_event")
    op.drop_table("alert_rule")
