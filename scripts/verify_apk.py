#!/usr/bin/env python3
"""APK 签名盘点（只输出公开信息，不读取 keystore 私钥）。

用法：
    python scripts/verify_apk.py path/to/app.apk [--expected-cert SHA256]

输出 JSON：APK SHA-256、包内签名方案、证书 SHA-256、证书 Subject。
证书 Subject 不是可信身份证明，发布比对必须使用 SHA-256 指纹。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

V2_ID = 0x7109871A
V3_ID = 0xF05368C0


def _read_lp(buf: bytes, off: int) -> tuple[bytes, int]:
    length = struct.unpack_from("<I", buf, off)[0]
    off += 4
    return buf[off : off + length], off + length


def _parse_signing_block(apk: Path) -> dict:
    data = apk.read_bytes()
    result: dict = {"apk_sha256": hashlib.sha256(data).hexdigest().upper(), "size": len(data)}
    if len(data) < 32:
        return result

    magic = data[-16:]
    result["signing_block_magic"] = magic.decode("latin-1")
    if magic != b"APK Sig Block 42":
        return result

    size = struct.unpack_from("<Q", data, len(data) - 24)[0]
    start = len(data) - size - 8
    block = data[start:]
    pairs = block[8:-24]
    off = 0
    found: dict[int, bytes] = {}
    while off < len(pairs):
        pair_len = struct.unpack_from("<Q", pairs, off)[0]
        pair_id = struct.unpack_from("<I", pairs, off + 8)[0]
        found[pair_id] = pairs[off + 12 : off + pair_len]
        off += 8 + pair_len

    certs: list[dict] = []
    schemes: list[str] = []
    for block_id, name in ((V2_ID, "v2"), (V3_ID, "v3")):
        value = found.get(block_id)
        if value is None:
            continue
        schemes.append(name)
        signers, _ = _read_lp(value, 0)
        signer, _ = _read_lp(signers, 0)
        signed_data, _ = _read_lp(signer, 0)
        _digests, off2 = _read_lp(signed_data, 0)
        cert_seq, _ = _read_lp(signed_data, off2)
        off3 = 0
        while off3 < len(cert_seq):
            der, off3 = _read_lp(cert_seq, off3)
            certs.append({"scheme": name, "der": der})
    result["schemes"] = schemes
    result["certs"] = certs
    return result


def _openssl_cert_info(der: bytes) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".der") as handle:
        handle.write(der)
        handle.flush()
        info = subprocess.run(
            ["openssl", "x509", "-inform", "DER", "-in", handle.name, "-noout", "-subject"],
            capture_output=True,
            text=True,
            check=False,
        )
        subject = info.stdout.strip().removeprefix("subject=").strip() if info.returncode == 0 else None
        return {"sha256": hashlib.sha256(der).hexdigest().upper(), "subject": subject}


def _v1_certs(apk: Path) -> list[dict]:
    certs: list[dict] = []
    with zipfile.ZipFile(apk) as archive:
        for name in archive.namelist():
            if not (name.startswith("META-INF/") and name.endswith((".RSA", ".DSA", ".EC"))):
                continue
            der = archive.read(name)
            with tempfile.NamedTemporaryFile(suffix=".p7b") as handle:
                handle.write(der)
                handle.flush()
                pem = subprocess.run(
                    ["openssl", "pkcs7", "-inform", "DER", "-in", handle.name, "-print_certs"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            if pem.returncode != 0 or "BEGIN CERTIFICATE" not in pem.stdout:
                certs.append({"scheme": "v1", "file": name, "sha256": None})
                continue
            for block in pem.stdout.split("-----END CERTIFICATE-----"):
                if "BEGIN CERTIFICATE" not in block:
                    continue
                cert_pem = block[block.index("-----BEGIN CERTIFICATE-----"):] + "-----END CERTIFICATE-----\n"
                info = subprocess.run(
                    ["openssl", "x509", "-noout", "-subject", "-fingerprint", "-sha256"],
                    input=cert_pem, capture_output=True, text=True, check=False,
                )
                sha = None
                for line in info.stdout.splitlines():
                    if "Fingerprint=" in line:
                        sha = line.split("=", 1)[1].replace(":", "").strip().upper()
                certs.append({"scheme": "v1", "file": name, "sha256": sha,
                              "subject": next((l.split("subject=", 1)[1].strip()
                                                for l in info.stdout.splitlines() if l.startswith("subject=")), None)})
    return certs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("apk", type=Path)
    parser.add_argument("--expected-cert", default=None, help="预期的证书 SHA-256（冒号可有可无）")
    args = parser.parse_args()

    if not args.apk.exists():
        parser.error(f"APK 不存在：{args.apk}")

    info = _parse_signing_block(args.apk)
    certs = _v1_certs(args.apk)
    for cert in info.pop("certs", []):
        certs.append({"scheme": cert["scheme"], **_openssl_cert_info(cert["der"])})
    info["certs"] = certs
    info["schemes"] = sorted({c["scheme"] for c in certs} | set(info.get("schemes", [])))
    info["v2_v3_block_present"] = info.get("signing_block_magic") == "APK Sig Block 42"
    fingerprints = {c.get("sha256") for c in certs if c.get("sha256")}
    if args.expected_cert:
        expected = args.expected_cert.replace(":", "").upper()
        info["expected_cert_match"] = expected in fingerprints
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
