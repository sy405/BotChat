"""消息引用附件：messages.attachment_id

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-31
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    binder = op.get_bind()
    cols = {c["name"] for c in sa.inspect(binder).get_columns("messages")}
    if "attachment_id" not in cols:
        op.add_column("messages", sa.Column("attachment_id", sa.String(length=32), nullable=True))
        op.create_index("ix_messages_attachment_id", "messages", ["attachment_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_messages_attachment_id", table_name="messages")
    op.drop_column("messages", "attachment_id")
