"""新增基线表

Revision ID: 0003_baseline
Revises: 0002_run_error
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_baseline"
down_revision: Union[str, None] = "0002_run_error"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "baseline",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "scenario_id",
            sa.Integer(),
            sa.ForeignKey("scenario.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "env_id",
            sa.Integer(),
            sa.ForeignKey("environment.id"),
            nullable=False,
        ),
        sa.Column(
            "run_id",
            sa.String(length=64),
            sa.ForeignKey("test_run.run_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "scenario_id", "env_id", "name", name="uq_baseline_scenario_env_name"
        ),
    )
    op.create_index("ix_baseline_scenario_id", "baseline", ["scenario_id"])
    op.create_index("ix_baseline_env_id", "baseline", ["env_id"])


def downgrade() -> None:
    op.drop_index("ix_baseline_env_id", table_name="baseline")
    op.drop_index("ix_baseline_scenario_id", table_name="baseline")
    op.drop_table("baseline")
