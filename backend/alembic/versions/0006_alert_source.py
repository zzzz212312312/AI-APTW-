"""告警事件支持基础设施来源与统一去重键

Revision ID: 0006_alert_source
Revises: 0005_run_name
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_alert_source"
down_revision: Union[str, None] = "0005_run_name"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 基础设施告警不关联规则与压测任务，先解除旧唯一约束并放开非空限制
    op.drop_constraint("uq_alert_event_rule_run", "alert_event", type_="unique")
    op.alter_column(
        "alert_event", "rule_id", existing_type=sa.Integer(), nullable=True
    )
    op.alter_column(
        "alert_event",
        "run_id",
        existing_type=sa.String(length=64),
        nullable=True,
    )

    op.add_column(
        "alert_event",
        sa.Column(
            "source",
            sa.String(length=10),
            nullable=False,
            server_default="gate",
        ),
    )
    op.add_column(
        "alert_event", sa.Column("dedupe_key", sa.String(length=200), nullable=True)
    )

    # 历史事件全部来自压测门禁，按规则+任务回填去重键
    op.execute(
        "UPDATE alert_event "
        "SET dedupe_key = 'rule:' || rule_id || ':run:' || run_id"
    )
    op.create_unique_constraint(
        "uq_alert_event_dedupe_key", "alert_event", ["dedupe_key"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_alert_event_dedupe_key", "alert_event", type_="unique")
    op.drop_column("alert_event", "dedupe_key")

    # 基础设施事件无法回填规则/任务，降级前必须清理，否则无法恢复非空约束
    op.execute("DELETE FROM alert_event WHERE source = 'infra'")
    op.drop_column("alert_event", "source")

    op.alter_column(
        "alert_event",
        "run_id",
        existing_type=sa.String(length=64),
        nullable=False,
    )
    op.alter_column(
        "alert_event", "rule_id", existing_type=sa.Integer(), nullable=False
    )
    op.create_unique_constraint(
        "uq_alert_event_rule_run", "alert_event", ["rule_id", "run_id"]
    )
