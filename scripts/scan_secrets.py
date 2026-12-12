#!/usr/bin/env python3
"""敏感文件与疑似密钥扫描（仓库/发布包通用）。

用法：
    python scripts/scan_secrets.py [路径] [--json]

退出码：发现高危问题返回 1。
只报告文件、行号和类型，不打印命中的秘密内容。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BANNED_NAMES = {
    ".env", "key.properties", "local.properties",
}
BANNED_SUFFIXES = {
    ".jks", ".keystore", ".p12", ".pfx", ".pem", ".key",
}
TEXT_SUFFIXES = {".md", ".py", ".yml", ".yaml", ".json", ".toml", ".ini", ".sh", ".txt", ".dart", ".properties", ".example", ""}

PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("jwt_secret_assignment", re.compile(r"(?i)BOTCHAT_SECRET_KEY\s*=\s*([^\s#]+)")),
    ("keystore_password", re.compile(r"(?i)(?:keystore|key)\s*密码\s*[:：]\s*\S+")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
]

ALLOWED_SECRET_PLACEHOLDERS = {
    "CHANGE-ME-IN-PRODUCTION-USE-A-RANDOM-64-CHAR-STRING",
    "CHANGE-ME-PLEASE-SET-A-RANDOM-64-CHAR-STRING",
    "",
}


def is_binary(path: Path) -> bool:
    try:
        chunk = path.read_bytes()[:4096]
    except OSError:
        return True
    return b"\x00" in chunk


def scan(root: Path) -> list[dict]:
    issues: list[dict] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", ".venv", "node_modules", "__pycache__", "build", "dist"} for part in path.parts):
            continue
        name = path.name
        suffix = path.suffix.lower()
        if name in BANNED_NAMES or suffix in BANNED_SUFFIXES:
            issues.append({"path": str(path.relative_to(root)), "type": "secret_file", "line": None})
            continue
        if suffix not in TEXT_SUFFIXES or is_binary(path):
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            for kind, pattern in PATTERNS:
                match = pattern.search(line)
                if not match:
                    continue
                if kind == "jwt_secret_assignment":
                    value = match.group(1).strip().strip('"').strip("'")
                    if value in ALLOWED_SECRET_PLACEHOLDERS or value.startswith("$"):
                        continue
                    if any(marker in value for marker in (
                        "替换", "生成", "<", "your", "YOUR", "openssl", "RANDOM", "__", "/", ".*"
                    )):
                        continue
                    if value.startswith("test-") or value.startswith("migration-test"):
                        continue
                issues.append({"path": str(path.relative_to(root)), "type": kind, "line": number})
    return issues


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", default=".")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = Path(args.path).resolve()
    issues = scan(root)
    if args.json:
        print(json.dumps(issues, ensure_ascii=False, indent=2))
    else:
        if not issues:
            print("OK：未发现敏感文件或疑似密钥")
        for issue in issues:
            location = f"{issue['path']}:{issue['line']}" if issue["line"] else issue["path"]
            print(f"[HIGH] {issue['type']}  {location}")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
