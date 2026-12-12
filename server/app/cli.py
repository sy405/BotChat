"""服务器主机管理员本地命令（不要做成公网 HTTP 接口）。

用法（在 server/ 目录）：
    python -m app.cli status
    python -m app.cli rotate-setup-token
    python -m app.cli reset-owner --username admin [--password '新密码']
"""
from __future__ import annotations

import argparse
import getpass
import sys

from .core.database import SessionLocal, init_db
from .core.security import hash_password
from .core.setup import ensure_instance_state, rotate_setup_token, setup_token_file
from .models.base import (
    AccountType,
    AppState,
    Channel,
    ChannelType,
    Member,
    MemberRole,
    Server,
    User,
)


def cmd_status() -> int:
    init_db()
    with SessionLocal() as db:
        ensure_instance_state(db)
        state = db.get(AppState, 1)
        owners = db.query(User).filter(User.account_type == AccountType.OWNER).count()
        print(f"initialized={bool(state and state.initialized_at)} owners={owners}")
        if not (state and state.initialized_at):
            print(f"setup_token_file={setup_token_file()}")
    return 0


def cmd_rotate() -> int:
    init_db()
    with SessionLocal() as db:
        ensure_instance_state(db)
        try:
            path = rotate_setup_token(db)
        except RuntimeError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 1
        print(f"已生成新的初始化令牌文件：{path}")
    return 0


def cmd_reset_owner(username: str, password: str | None) -> int:
    init_db()
    with SessionLocal() as db:
        ensure_instance_state(db)
        user = db.query(User).filter(User.username == username).first()
        if not user:
            print(f"错误：用户 {username!r} 不存在", file=sys.stderr)
            return 1

        user.is_active = True
        user.account_type = AccountType.OWNER
        user.token_version += 1
        if password:
            user.password_hash = hash_password(password)

        membership = (
            db.query(Member)
            .filter(Member.user_id == user.id, Member.role == MemberRole.OWNER)
            .first()
        )
        if not membership:
            srv = Server(
                name=f"{user.display_name or user.username} 的服务器",
                description="恢复所有者时创建",
                owner_id=user.id,
            )
            db.add(srv)
            db.flush()
            db.add(Member(server_id=srv.id, user_id=user.id, role=MemberRole.OWNER))
            db.add(Channel(server_id=srv.id, name="general", topic="默认频道",
                           channel_type=ChannelType.TEXT, position=0))
        db.commit()
    print(f"已恢复 {username} 的服务器所有者身份；所有旧令牌已撤销。")
    print("请用该账号重新登录。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="查看初始化状态")
    sub.add_parser("rotate-setup-token", help="重新生成一次性初始化令牌")

    p_reset = sub.add_parser("reset-owner", help="本地恢复 Owner（需要主机访问权限）")
    p_reset.add_argument("--username", required=True)
    p_reset.add_argument("--password", default=None, help="可选：同时重置密码（交互输入更安全）")
    p_reset.add_argument("--ask-password", action="store_true", help="从终端读取新密码")

    args = parser.parse_args(argv)
    if args.command == "status":
        return cmd_status()
    if args.command == "rotate-setup-token":
        return cmd_rotate()
    if args.command == "reset-owner":
        pwd = args.password
        if args.ask_password:
            pwd = getpass.getpass("新密码（留空表示不修改）：") or None
        return cmd_reset_owner(args.username, pwd)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
