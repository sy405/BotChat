"""成员 ID 分配：在服务器范围内生成唯一的 C-/O-/Bot- 前缀 ID。"""
from sqlalchemy.orm import Session

from ..models.base import (
    AccountType,
    Member,
    MemberRole,
    generate_member_code,
    member_code_prefix,
)


def allocate_member_code(
    db: Session,
    server_id: str,
    account_type: AccountType,
    role: MemberRole,
) -> str:
    """在指定服务器内分配一个唯一的成员 ID。"""
    prefix = member_code_prefix(account_type, role)
    for _ in range(50):
        code = generate_member_code(prefix)
        exists = (
            db.query(Member)
            .filter(Member.server_id == server_id, Member.member_code == code)
            .first()
        )
        if not exists:
            return code
    raise RuntimeError("无法分配唯一的成员 ID")
