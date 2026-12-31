"""AES-128-CBC: thư viện `cryptography` hoặc fallback thuần Python."""

from __future__ import annotations

from errors import AuthError


# --------------------------------------------------------------------------- #
# AES-128-CBC: thư viện hoặc fallback thuần Python
# --------------------------------------------------------------------------- #
try:
    from cryptography.hazmat.primitives import padding as _pad
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    AES_BACKEND = "cryptography"

    def aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
        p = _pad.PKCS7(128).padder()
        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        return enc.update(p.update(data) + p.finalize()) + enc.finalize()

    def aes_cbc_decrypt(key: bytes, iv: bytes, ct: bytes) -> bytes:
        try:
            dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
            u = _pad.PKCS7(128).unpadder()
            return u.update(dec.update(ct) + dec.finalize()) + u.finalize()
        except ValueError as e:
            raise AuthError("padding không hợp lệ") from e

except ImportError:                                       # ---- fallback thuần Python
    AES_BACKEND = "pure-python"

    def _rotl8(x: int, s: int) -> int:
        return ((x << s) | (x >> (8 - s))) & 0xFF

    def _gen_sbox():
        sbox = [0] * 256
        p = q = 1
        while True:
            p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)) & 0xFF
            q = (q ^ (q << 1)) & 0xFF
            q = (q ^ (q << 2)) & 0xFF
            q = (q ^ (q << 4)) & 0xFF
            if q & 0x80:
                q ^= 0x09
            sbox[p] = q ^ _rotl8(q, 1) ^ _rotl8(q, 2) ^ _rotl8(q, 3) ^ _rotl8(q, 4) ^ 0x63
            if p == 1:
                break
        sbox[0] = 0x63
        return sbox

    _SBOX = _gen_sbox()
    _INV = [0] * 256
    for _i, _v in enumerate(_SBOX):
        _INV[_v] = _i
    _RCON = [1, 2, 4, 8, 16, 32, 64, 128, 27, 54]

    def _xt(a: int) -> int:
        return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1

    def _gm(a: int, b: int) -> int:
        r = 0
        while b:
            if b & 1:
                r ^= a
            a = _xt(a)
            b >>= 1
        return r

    def _expand(key: bytes):
        w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
        for i in range(4, 44):
            t = w[i - 1][:]
            if i % 4 == 0:
                t = [_SBOX[b] for b in t[1:] + t[:1]]
                t[0] ^= _RCON[i // 4 - 1]
            w.append([a ^ b for a, b in zip(w[i - 4], t)])
        return [sum(w[4 * r:4 * r + 4], []) for r in range(11)]

    def _shift(s, inv=False):
        o = [0] * 16
        for c in range(4):
            for r in range(4):
                if inv:
                    o[r + 4 * ((c + r) % 4)] = s[r + 4 * c]
                else:
                    o[r + 4 * c] = s[r + 4 * ((c + r) % 4)]
        return o

    def _mix(s, inv=False):
        m = (14, 11, 13, 9) if inv else (2, 3, 1, 1)
        o = []
        for c in range(4):
            a = s[4 * c:4 * c + 4]
            for r in range(4):
                o.append(_gm(a[0], m[(0 - r) % 4]) ^ _gm(a[1], m[(1 - r) % 4]) ^
                         _gm(a[2], m[(2 - r) % 4]) ^ _gm(a[3], m[(3 - r) % 4]))
        return o

    def _enc_block(rk, blk: bytes) -> bytes:
        s = [b ^ k for b, k in zip(blk, rk[0])]
        for r in range(1, 10):
            s = _mix(_shift([_SBOX[b] for b in s]))
            s = [a ^ b for a, b in zip(s, rk[r])]
        s = _shift([_SBOX[b] for b in s])
        return bytes(a ^ b for a, b in zip(s, rk[10]))

    def _dec_block(rk, blk: bytes) -> bytes:
        s = [b ^ k for b, k in zip(blk, rk[10])]
        for r in range(9, 0, -1):
            s = [_INV[b] for b in _shift(s, True)]
            s = _mix([a ^ b for a, b in zip(s, rk[r])], True)
        s = [_INV[b] for b in _shift(s, True)]
        return bytes(a ^ b for a, b in zip(s, rk[0]))

    def aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
        rk = _expand(key)
        n = 16 - len(data) % 16
        data += bytes([n]) * n
        out, prev = [], iv
        for i in range(0, len(data), 16):
            prev = _enc_block(rk, bytes(a ^ b for a, b in zip(data[i:i + 16], prev)))
            out.append(prev)
        return b"".join(out)

    def aes_cbc_decrypt(key: bytes, iv: bytes, ct: bytes) -> bytes:
        if not ct or len(ct) % 16:
            raise AuthError("độ dài ciphertext không hợp lệ")
        rk = _expand(key)
        out, prev = [], iv
        for i in range(0, len(ct), 16):
            blk = ct[i:i + 16]
            out.append(bytes(a ^ b for a, b in zip(_dec_block(rk, blk), prev)))
            prev = blk
        pt = b"".join(out)
        n = pt[-1]
        if not 1 <= n <= 16 or pt[-n:] != bytes([n]) * n:
            raise AuthError("padding không hợp lệ")
        return pt[:-n]
