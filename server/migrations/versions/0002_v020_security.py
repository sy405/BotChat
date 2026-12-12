"""0.2.0 安全加固：初始化状态、token 版本、成员 ID、消息幂等

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    bind = op.get_bind()
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def _indexes(table: str) -> set[str]:
    bind = op.get_bind()
    return {i["name"] for i in sa.inspect(bind).get_indexes(table)}


def upgrade() -> None:
    binder = op.get_bind()
    tables = set(sa.inspect(binder).get_table_names())

    # 0.1.0 之后的 main 分支可能已经通过 create_all 建过部分字段，全部按需添加，
    # 保证升级幂等。
    if "token_version" not in _columns("users"):
        op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))

    if "member_code" not in _columns("members"):
        op.add_column("members", sa.Column("member_code", sa.String(length=16), nullable=True))
        op.create_index("ix_members_member_code", "members", ["member_code"], unique=False)

    if "client_msg_id" not in _columns("messages"):
        op.add_column("messages", sa.Column("client_msg_id", sa.String(length=64), nullable=True))
        op.create_index("ix_messages_client_msg_id", "messages", ["client_msg_id"], unique=False)

    if "uq_message_idempotency" not in _indexes("messages"):
        op.create_index(
            "uq_message_idempotency",
            "messages",
            ["channel_id", "author_id", "client_msg_id"],
            unique=True,
        )

    if "ws_ticket_uses" not in tables:
        op.create_table(
            "ws_ticket_uses",
            sa.Column("jti", sa.String(length=64), primary_key=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_ws_ticket_uses_expires_at", "ws_ticket_uses", ["expires_at"], unique=False)

    if "app_state" not in tables:
        op.create_table(
            "app_state",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("initialized_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("setup_token_hash", sa.String(length=64), nullable=True),
            sa.Column("setup_token_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("ws_ticket_uses")
    op.drop_table("app_state")
    op.drop_index("uq_message_idempotency", table_name="messages")
    op.drop_index("ix_messages_client_msg_id", table_name="messages")
    with op.batch_alter_table("messages") as batch:
        batch.drop_column("client_msg_id")
    op.drop_index("ix_members_member_code", table_name="members")
    with op.batch_alter_table("members") as batch:
        batch.drop_column("member_code")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("token_version")
