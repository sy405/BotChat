"""私聊：channel_members 表

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-31
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    binder = op.get_bind()
    tables = set(sa.inspect(binder).get_table_names())
    if "channel_members" in tables:
        return
    op.create_table(
        "channel_members",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("channel_id", sa.String(length=32), sa.ForeignKey("channels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("channel_id", "user_id", name="uq_channel_member"),
    )
    op.create_index("ix_channel_members_channel_id", "channel_members", ["channel_id"], unique=False)
    op.create_index("ix_channel_members_user_id", "channel_members", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_channel_members_user_id", table_name="channel_members")
    op.drop_index("ix_channel_members_channel_id", table_name="channel_members")
    op.drop_table("channel_members")
