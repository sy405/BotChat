"""E2EE 密文标记：messages.encrypted

Revision ID: 0008
Revises: 0007
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    binder = op.get_bind()
    cols = {c["name"] for c in sa.inspect(binder).get_columns("messages")}
    if "encrypted" not in cols:
        op.add_column("messages", sa.Column("encrypted", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("messages", "encrypted")
