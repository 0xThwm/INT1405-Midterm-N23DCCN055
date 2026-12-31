"""JWT HS256 viết tay bằng stdlib (RFC 7519): ký, kiểm tra chữ ký, exp, chống alg=none."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time


class JWTError(Exception):
    """Token không hợp lệ (sai cấu trúc, sai chữ ký, hết hạn...)."""


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64d(s: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except Exception as exc:                                   # noqa: BLE001
        raise JWTError("base64 không hợp lệ") from exc


def _sign(secret: bytes, signing_input: bytes) -> str:
    return _b64e(hmac.new(secret, signing_input, hashlib.sha256).digest())


def encode(claims: dict, secret: bytes) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    h = _b64e(json.dumps(header, separators=(",", ":")).encode())
    p = _b64e(json.dumps(claims, separators=(",", ":")).encode())
    return f"{h}.{p}.{_sign(secret, f'{h}.{p}'.encode())}"


def decode(token: str, secret: bytes, now: float | None = None) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise JWTError("token phải có 3 phần")
    h, p, sig = parts
    try:
        header = json.loads(_b64d(h))
        claims = json.loads(_b64d(p))
    except (ValueError, UnicodeDecodeError) as exc:
        raise JWTError("header/payload không phải JSON") from exc
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise JWTError("thuật toán không được chấp nhận (chỉ HS256)")   # chặn alg=none
    if not hmac.compare_digest(sig.encode("utf-8"), _sign(secret, f"{h}.{p}".encode()).encode()):
        raise JWTError("chữ ký sai")
    if not isinstance(claims, dict):
        raise JWTError("payload không hợp lệ")
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)):
        raise JWTError("thiếu claim exp")
    if (time.time() if now is None else now) >= exp:
        raise JWTError("token đã hết hạn")
    return claims
