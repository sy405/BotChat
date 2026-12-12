"""日志配置与敏感信息脱敏。"""
from __future__ import annotations

import logging
import re

SENSITIVE_PATTERNS = [
    # Authorization: Bearer xxx / Basic xxx
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(bearer|basic|token)\s+[^\s,;]+"), r"\1\2 ***"),
    # token / password / secret / api_key 等 key=value 或 key: value
    (re.compile(r"(?i)((?:access_?token|refresh_?token|id_?token|password|passwd|secret|api[_-]?key|client[_-]?secret)\s*[=:]\s*)[^\s,;&]+"), r"\1***"),
    # URL 中的 token/ticket 查询参数
    (re.compile(r"(?i)([?&](?:token|ticket|access_token|password)=)[^&\s]+"), r"\1***"),
    # JWT（eyJ... 三段）
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "***JWT***"),
]


class SensitiveFilter(logging.Filter):
    """在日志记录进入 handler 前清洗敏感文本。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        for pattern, replacement in SENSITIVE_PATTERNS:
            message = pattern.sub(replacement, message)
        record.msg = message
        record.args = ()
        return True


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    handler.addFilter(SensitiveFilter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Uvicorn 自带 handler 会绕过 root 的 filter，统一接管。
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
