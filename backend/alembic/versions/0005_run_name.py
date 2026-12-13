"""test_run 增加任务名称字段

Revision ID: 0005_run_name
Revises: 0004_alert
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_run_name"
down_revision: Union[str, None] = "0004_alert"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("test_run", sa.Column("name", sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column("test_run", "name")
