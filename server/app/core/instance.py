"""服务实例标识：server_id 与 fingerprint。

server_id 唯一标识一个 Bot Chat 服务实例，跨 IP / 域名 / 迁移保持不变，
让客户端能区分「换了地址的同一个服务器」和「不同的服务器」。

fingerprint 用于服务器身份校验。当前用持久化的随机值；未来可升级为
Ed25519 公钥或 TLS 证书指纹。

标识持久化在 server 目录下的 .instance.json，首次启动自动生成。
"""
from __future__ import annotations

import json
import secrets
import uuid
from pathlib import Path

_DEFAULT_INSTANCE_FILE = Path(__file__).resolve().parent.parent.parent / ".instance.json"


def _instance_file() -> Path:
    from .config import get_settings

    configured = get_settings().instance_file
    return Path(configured) if configured else _DEFAULT_INSTANCE_FILE


class InstanceIdentity:
    def __init__(self) -> None:
        self.server_id: str = ""
        self.fingerprint: str = ""
        self._load()

    def _load(self) -> None:
        path = _instance_file()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.server_id = data["server_id"]
            self.fingerprint = data["fingerprint"]
        except (FileNotFoundError, json.JSONDecodeError, KeyError):
            self.server_id = f"bc_{uuid.uuid4().hex}"
            self.fingerprint = secrets.token_hex(32)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {"server_id": self.server_id, "fingerprint": self.fingerprint},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    def to_dict(self) -> dict:
        return {"server_id": self.server_id, "server_fingerprint": self.fingerprint}


# 进程级单例
identity = InstanceIdentity()
