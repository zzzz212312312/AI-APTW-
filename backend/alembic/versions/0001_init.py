"""初始化平台核心表

Revision ID: 0001_init
Revises:
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_init"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "project",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.create_table(
        "environment",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Integer(),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("headers_enc", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("project_id", "name"),
    )
    op.create_index("ix_environment_project_id", "environment", ["project_id"])

    op.create_table(
        "scenario",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Integer(),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("jmx_path", sa.String(length=500), nullable=False),
        sa.Column(
            "params_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("project_id", "name"),
    )
    op.create_index("ix_scenario_project_id", "scenario", ["project_id"])

    op.create_table(
        "test_run",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "scenario_id", sa.Integer(), sa.ForeignKey("scenario.id"), nullable=False
        ),
        sa.Column(
            "env_id", sa.Integer(), sa.ForeignKey("environment.id"), nullable=False
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("trigger_type", sa.String(length=20), nullable=False),
        sa.Column(
            "params_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("baseline_id", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCESS', 'FAILED', 'ABORTED')",
            name="ck_test_run_status",
        ),
    )
    op.create_index("ix_test_run_scenario_id", "test_run", ["scenario_id"])
    op.create_index("ix_test_run_status", "test_run", ["status"])
    op.create_index("ix_test_run_created_at", "test_run", ["created_at"])

    op.create_table(
        "run_summary",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(length=64),
            sa.ForeignKey("test_run.run_id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("tps_avg", sa.Numeric(12, 2), nullable=True),
        sa.Column("rt_avg", sa.Numeric(12, 2), nullable=True),
        sa.Column("rt_p50", sa.Numeric(12, 2), nullable=True),
        sa.Column("rt_p90", sa.Numeric(12, 2), nullable=True),
        sa.Column("rt_p95", sa.Numeric(12, 2), nullable=True),
        sa.Column("rt_p99", sa.Numeric(12, 2), nullable=True),
        sa.Column("error_rate", sa.Numeric(6, 4), nullable=True),
        sa.Column("total_samples", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("run_summary")
    op.drop_index("ix_test_run_created_at", table_name="test_run")
    op.drop_index("ix_test_run_status", table_name="test_run")
    op.drop_index("ix_test_run_scenario_id", table_name="test_run")
    op.drop_table("test_run")
    op.drop_index("ix_scenario_project_id", table_name="scenario")
    op.drop_table("scenario")
    op.drop_index("ix_environment_project_id", table_name="environment")
    op.drop_table("environment")
    op.drop_table("project")
