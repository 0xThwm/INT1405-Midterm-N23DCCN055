"""AES-256-GCM, HMAC lệnh, base64."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import sys


try:                                                      # ưu tiên thư viện `cryptography` (nhanh)
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    GCM_BACKEND = "cryptography"
except ImportError:                                       # fallback thuần Python: không cần pip install
    GCM_BACKEND = "pure-python"

    class InvalidTag(Exception):
        """Tag GCM không khớp (giống cryptography.exceptions.InvalidTag)."""

    def _gen_sbox():
        rotl = lambda x, s: ((x << s) | (x >> (8 - s))) & 0xFF            # noqa: E731
        sbox, p, q = [0] * 256, 1, 1
        while True:
            p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)) & 0xFF
            q = (q ^ (q << 1)) & 0xFF
            q = (q ^ (q << 2)) & 0xFF
            q = (q ^ (q << 4)) & 0xFF
            if q & 0x80:
                q ^= 0x09
            sbox[p] = q ^ rotl(q, 1) ^ rotl(q, 2) ^ rotl(q, 3) ^ rotl(q, 4) ^ 0x63
            if p == 1:
                break
        sbox[0] = 0x63
        return sbox

    _SB = _gen_sbox()

    def _xt(a):
        return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1

    def _expand(key: bytes):
        nk = len(key) // 4
        nr = nk + 6
        w = [list(key[i:i + 4]) for i in range(0, len(key), 4)]
        rcon = 1
        for i in range(nk, 4 * (nr + 1)):
            t = w[i - 1][:]
            if i % nk == 0:
                t = [_SB[b] for b in t[1:] + t[:1]]
                t[0] ^= rcon
                rcon = _xt(rcon)
            elif nk > 6 and i % nk == 4:
                t = [_SB[b] for b in t]
            w.append([x ^ y for x, y in zip(w[i - nk], t)])
        return [sum(w[4 * r:4 * r + 4], []) for r in range(nr + 1)], nr

    def _enc_block(rk, nr, blk: bytes) -> bytes:
        s = [b ^ k for b, k in zip(blk, rk[0])]
        for r in range(1, nr + 1):
            s = [_SB[b] for b in s]
            s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]            # ShiftRows
            if r != nr:                                                     # MixColumns
                o = []
                for c in range(4):
                    a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                    o += [_xt(a0) ^ _xt(a1) ^ a1 ^ a2 ^ a3, a0 ^ _xt(a1) ^ _xt(a2) ^ a2 ^ a3,
                          a0 ^ a1 ^ _xt(a2) ^ _xt(a3) ^ a3, _xt(a0) ^ a0 ^ a1 ^ a2 ^ _xt(a3)]
                s = o
            s = [x ^ k for x, k in zip(s, rk[r])]
        return bytes(s)

    _R = 0xE1 << 120

    def _gmul(x: int, y: int) -> int:
        z, v = 0, y
        for i in range(127, -1, -1):
            if (x >> i) & 1:
                z ^= v
            v = (v >> 1) ^ _R if v & 1 else v >> 1
        return z

    def _ghash(h: int, aad: bytes, ct: bytes) -> int:
        def blocks(d):
            for i in range(0, len(d), 16):
                yield int.from_bytes(d[i:i + 16].ljust(16, b"\0"), "big")
        y = 0
        for blk in list(blocks(aad)) + list(blocks(ct)) + [(len(aad) * 8 << 64) | (len(ct) * 8)]:
            y = _gmul(y ^ blk, h)
        return y

    class AESGCM:
        """AES-GCM (NIST SP 800-38D), nonce 96-bit, tag 16 byte; cùng giao diện với cryptography."""

        def __init__(self, key: bytes):
            if len(key) not in (16, 24, 32):
                raise ValueError("khóa AES phải 16/24/32 byte")
            self.rk, self.nr = _expand(key)
            self.h = int.from_bytes(_enc_block(self.rk, self.nr, bytes(16)), "big")

        def _ctr(self, nonce: bytes, data: bytes) -> bytes:
            out = bytearray()
            for i in range(0, len(data), 16):
                ks = _enc_block(self.rk, self.nr, nonce + (2 + i // 16).to_bytes(4, "big"))
                out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
            return bytes(out)

        def _tag(self, nonce: bytes, aad: bytes, ct: bytes) -> bytes:
            ek = _enc_block(self.rk, self.nr, nonce + (1).to_bytes(4, "big"))
            return (int.from_bytes(ek, "big") ^ _ghash(self.h, aad, ct)).to_bytes(16, "big")

        def encrypt(self, nonce: bytes, data: bytes, aad: bytes | None) -> bytes:
            if len(nonce) != 12:
                raise ValueError("nonce phải 12 byte")
            ct = self._ctr(nonce, data)
            return ct + self._tag(nonce, aad or b"", ct)

        def decrypt(self, nonce: bytes, data: bytes, aad: bytes | None) -> bytes:
            if len(nonce) != 12 or len(data) < 16:
                raise InvalidTag()
            ct, tag = data[:-16], data[-16:]
            if not hmac.compare_digest(tag, self._tag(nonce, aad or b"", ct)):
                raise InvalidTag()
            return self._ctr(nonce, ct)


# --------------------------------------------------------------------------- #
# Primitive
# --------------------------------------------------------------------------- #
def b64e(b: bytes) -> str:
    return base64.b64encode(b).decode()


def b64d(s: str) -> bytes:
    return base64.b64decode(s.encode(), validate=True)


def gcm_encrypt(key: bytes, aad: bytes, pt: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, pt, aad)


def gcm_decrypt(key: bytes, aad: bytes, blob: bytes) -> bytes:
    if len(blob) < 12 + 16:
        raise InvalidTag()
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad)


def leaf_key_from_secret(secret: bytes) -> bytes:
    """Secret đăng ký phải có entropy cao trong thực tế; ở lab dùng chuỗi mẫu."""
    return hashlib.sha256(b"lab10-leaf|" + secret).digest()


def make_mac(leaf_key: bytes, kind: str, member: int, nonce: str, payload: bytes = b"") -> str:
    return hmac.new(leaf_key, f"{kind}|{member}|{nonce}|".encode() + payload,
                    hashlib.sha256).hexdigest()
