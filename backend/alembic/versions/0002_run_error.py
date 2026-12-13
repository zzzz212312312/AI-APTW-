"""test_run 增加失败原因字段

Revision ID: 0002_run_error
Revises: 0001_init
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_run_error"
down_revision: Union[str, None] = "0001_init"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("test_run", sa.Column("error_message", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("test_run", "error_message")
