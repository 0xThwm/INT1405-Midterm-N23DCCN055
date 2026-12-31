"""seal/unseal (AES-CBC + HMAC-SHA256, encrypt-then-MAC), khóa dài hạn, base64."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

from aes import aes_cbc_decrypt, aes_cbc_encrypt
from errors import AuthError


# --------------------------------------------------------------------------- #
# Primitive: seal / unseal (AES-CBC + HMAC-SHA256, encrypt-then-MAC)
# --------------------------------------------------------------------------- #
def _derive(key: bytes, label: bytes) -> bytes:
    return hmac.new(key, b"lab09-kdf|" + label, hashlib.sha256).digest()


def seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    """Trả về IV(16) || ciphertext || HMAC(32)."""
    iv = os.urandom(16)
    ct = aes_cbc_encrypt(_derive(key, b"enc")[:16], iv, plaintext)
    tag = hmac.new(_derive(key, b"mac"), aad + b"|" + iv + ct, hashlib.sha256).digest()
    return iv + ct + tag


def unseal(key: bytes, blob: bytes, aad: bytes) -> bytes:
    if len(blob) < 16 + 16 + 32:
        raise AuthError("message quá ngắn")
    iv, ct, tag = blob[:16], blob[16:-32], blob[-32:]
    exp = hmac.new(_derive(key, b"mac"), aad + b"|" + iv + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, exp):                 # kiểm HMAC TRƯỚC khi giải mã
        raise AuthError("HMAC verification FAILED")
    return aes_cbc_decrypt(_derive(key, b"enc")[:16], iv, ct)


def long_term_key(name: str, secret: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", secret, b"lab09-salt|" + name.encode(), 100_000, 32)


def b64e(b: bytes) -> str:
    return base64.b64encode(b).decode()


def b64d(s: str) -> bytes:
    return base64.b64decode(s.encode(), validate=True)
