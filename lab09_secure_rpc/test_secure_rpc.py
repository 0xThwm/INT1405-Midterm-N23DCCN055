"""Unit test cho Lab 09."""

from __future__ import annotations

import os
import threading
import unittest

from aes import aes_cbc_decrypt, aes_cbc_encrypt
from client import SecureClient
from crypto import seal, unseal
from demo import keys_from_secrets
from errors import AuthError, RPCError
from kdc import KDC
from server import SecureServer
from wire import make_server, recv_msg


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #
class Tests(unittest.TestCase):
    def test_aes_fips197_vector(self):
        """FIPS-197 Appendix C.1 (AES-128) - kiểm chứng AES, dùng CBC với IV=0 (1 block)."""
        key = bytes(range(16))
        pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        expect = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
        ct = aes_cbc_encrypt(key, b"\x00" * 16, pt)         # block đầu của CBC(IV=0) = ECB
        self.assertEqual(ct[:16], expect)
        self.assertEqual(aes_cbc_decrypt(key, b"\x00" * 16, ct), pt)

    def test_seal_roundtrip_tamper_wrongkey_context(self):
        k = os.urandom(32)
        blob = seal(k, b"hello", b"ctx")
        self.assertEqual(unseal(k, blob, b"ctx"), b"hello")
        bad = bytearray(blob); bad[20] ^= 1
        with self.assertRaises(AuthError):
            unseal(k, bytes(bad), b"ctx")
        with self.assertRaises(AuthError):
            unseal(os.urandom(32), blob, b"ctx")
        with self.assertRaises(AuthError):                # dán chéo ngữ cảnh bị chặn
            unseal(k, blob, b"other-ctx")

    def test_iv_random(self):
        k = os.urandom(32)
        self.assertNotEqual(seal(k, b"x", b"c"), seal(k, b"x", b"c"))

    def test_replay_cache_and_window(self):
        sv = SecureServer("Bob", os.urandom(32), window=30)
        now = 1000.0
        sv.check_fresh("s", "n1", now, now)
        with self.assertRaises(AuthError):
            sv.check_fresh("s", "n1", now, now + 1)       # nonce lặp
        with self.assertRaises(AuthError):
            sv.check_fresh("s", "n2", now - 31, now)      # quá cũ
        with self.assertRaises(AuthError):
            sv.check_fresh("s", "n3", now + 31, now)      # từ tương lai
        sv.check_fresh("other", "n1", now, now)           # session khác: nonce độc lập

    def test_end_to_end(self):
        kp, sp = 19301, 19302
        keys = keys_from_secrets()
        kdc = KDC(keys)
        sv = SecureServer("Bob", keys["Bob"])
        for port, fn in ((kp, kdc.handle), (sp, sv.handle)):
            srv = make_server(port, fn)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        c = SecureClient("Alice", keys["Alice"], kp, sp, verbose=False)
        c.connect("Bob")
        self.assertEqual(c.call("Write", "Balance", 500), "OK")
        self.assertEqual(c.call("Read", "Balance"), 500)
        # replay
        c.sock.sendall(c.last_frame)
        self.assertEqual(recv_msg(c.sock)["type"], "ERROR")
        # sau lỗi, kênh vẫn dùng được
        self.assertEqual(c.call("Read", "Balance"), 500)
        # replay sang kết nối mới
        old = c.last_frame
        c.connect("Bob")
        c.sock.sendall(old)
        self.assertEqual(recv_msg(c.sock)["type"], "ERROR")
        c.close()
        # Mallory không có khóa -> KDC từ chối
        m = SecureClient("Mallory", os.urandom(32), kp, sp, verbose=False)
        with self.assertRaises(RPCError):
            m.get_ticket("Bob")

    def test_expired_ticket_rejected(self):
        kp, sp = 19303, 19304
        keys = keys_from_secrets()
        kdc = KDC(keys, lifetime=-1)                      # ticket hết hạn ngay
        sv = SecureServer("Bob", keys["Bob"])
        for port, fn in ((kp, kdc.handle), (sp, sv.handle)):
            srv = make_server(port, fn)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        c = SecureClient("Alice", keys["Alice"], kp, sp, verbose=False)
        with self.assertRaises(RPCError):
            c.connect("Bob")

    def test_review_math_slides_37_38(self):
        # RSA p=3,q=11,e=3,d=7
        self.assertEqual((7 * 3) % 20, 1)
        self.assertEqual(pow(4, 3, 33), 31)
        self.assertEqual(pow(31, 7, 33), 4)
        self.assertEqual(100 * 99 // 2, 4950)
        # Diffie-Hellman p=23,g=5,a=6,b=15
        A, B = pow(5, 6, 23), pow(5, 15, 23)
        self.assertEqual((A, B), (8, 19))
        self.assertEqual(pow(B, 6, 23), 2)
        self.assertEqual(pow(A, 15, 23), 2)
        self.assertEqual(2 + 1, 3)                        # m = c + 1


if __name__ == "__main__":
    unittest.main()
