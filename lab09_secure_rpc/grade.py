#!/usr/bin/env python3
"""Bo cham tu dong Lab 09 - Secure RPC & KDC Authentication Proxy (stdlib only).

Chay:  python3 grade.py          (hoac ./run_grader.sh)
Rubric (Lecture 09, slide 40): KDC handshake & ticket generation 35 | AES encryption & HMAC channel 30 |
Nonce replay mitigation 25 | Documentation & code structure 10.
In "TOTAL SCORE: X/100" o dong cuoi va ghi grade_result.json.
"""
from __future__ import annotations
# --- Windows: ep UTF-8 cho console va tien trinh con (tranh UnicodeEncodeError/cp1252) ---
import os as _os, subprocess as _sp, sys as _sys
_os.environ["PYTHONUTF8"] = "1"
_os.environ["PYTHONIOENCODING"] = "utf-8"
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
_popen_init = _sp.Popen.__init__


def _utf8_popen_init(self, *a, **k):
    if k.get("text") or k.get("universal_newlines"):
        k.setdefault("encoding", "utf-8")
        k.setdefault("errors", "replace")
    _popen_init(self, *a, **k)


_sp.Popen.__init__ = _utf8_popen_init
# ---------------------------------------------------------------------------------------

import contextlib
import io
import json
import os
import random
import re
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA: list = []
_stacks: list = []


class Crit:
    def __init__(self, name: str, maxpts: int):
        self.name, self.max, self.checks = name, maxpts, []
        CRITERIA.append(self)

    def check(self, desc: str, pts: int, fn) -> bool:
        ok, note = False, ""
        try:
            ok = bool(fn())
        except Exception as e:  # noqa: BLE001 - mot check hong khong lam sap grader
            note = f" [{type(e).__name__}: {e}]"
        got = pts if ok else 0
        self.checks.append({"desc": desc, "max": pts, "score": got, "passed": ok})
        print(f"[{'PASS' if ok else 'FAIL'}] {self.name} :: {desc}{note} (+{got}/{pts})", flush=True)
        return ok

    @property
    def score(self) -> int:
        return sum(c["score"] for c in self.checks)


def free_ports(n=2):
    for _ in range(300):
        base = random.randint(20000, 60000)
        socks = []
        try:
            for i in range(n):
                s = socket.socket()
                s.bind(("127.0.0.1", base + i))
                socks.append(s)
            return [base + i for i in range(n)]
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise RuntimeError("khong tim duoc cong trong")


_KEYS = {}


def keys():
    if not _KEYS:
        from demo import keys_from_secrets
        _KEYS.update(keys_from_secrets())
    return _KEYS


class Stack:
    """KDC + SecureServer chay bang thread trong process nay, cong tu do."""

    def __init__(self, lifetime=None, window=None):
        from kdc import KDC
        from server import SecureServer
        from wire import make_server
        self.kp, self.sp = free_ports(2)
        k = keys()
        self.kdc = KDC(k) if lifetime is None else KDC(k, lifetime=lifetime)
        self.srv = SecureServer("Bob", k["Bob"]) if window is None else SecureServer("Bob", k["Bob"], window=window)
        self.servers = []
        for port, fn in ((self.kp, self.kdc.handle), (self.sp, self.srv.handle)):
            s = make_server(port, fn)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.servers.append(s)
        self.clients = []
        _stacks.append(self)

    def client(self, name="Alice", verbose=False, key=None):
        from client import SecureClient
        c = SecureClient(name, key if key is not None else keys()[name], self.kp, self.sp, verbose=verbose)
        self.clients.append(c)
        return c

    def raw(self):
        s = socket.create_connection(("127.0.0.1", self.sp), timeout=5)
        return s

    def close(self):
        for c in self.clients:
            with contextlib.suppress(Exception):
                c.close()
        for s in self.servers:
            with contextlib.suppress(Exception):
                s.shutdown()
                s.server_close()


def ticket_plain(ticket: bytes):
    from crypto import unseal
    return json.loads(unseal(keys()["Bob"], ticket, b"ticket"))


# ------------------------------------------------------------------ A. KDC handshake & ticket (35)
def grade_kdc():
    c = Crit("KDC handshake & ticket generation", 35)
    from crypto import b64d, b64e, seal, unseal
    from errors import AuthError, RPCError
    from wire import make_server, recv_msg, send_msg

    def handshake_ok():
        st = Stack()
        a = st.client()
        a.connect("Bob")
        return a.call("Write", "Balance", 500) == "OK" and a.call("Read", "Balance") == 500
    c.check("Needham-Schroeder: xin ticket -> handshake -> RPC Write/Read thanh cong", 6, handshake_ok)

    def unknown_principal():
        st = Stack()
        m = st.client("Mallory", key=os.urandom(32))
        ok1 = False
        try:
            m.get_ticket("Bob")
        except RPCError:
            ok1 = True
        a = st.client()
        ok2 = False
        try:
            a.get_ticket("Eve")                                # dich khong ton tai
        except RPCError:
            ok2 = True
        return ok1 and ok2
    c.check("KDC tu choi principal la (Mallory) va dich khong ton tai", 4, unknown_principal)

    def ticket_props():
        st = Stack()
        a1, a2 = st.client(), st.client()
        a1.get_ticket("Bob")
        a2.get_ticket("Bob")
        fresh = a1.k_ab != a2.k_ab and len(a1.k_ab) >= 16 and a1.ticket != a2.ticket
        t = ticket_plain(a1.ticket)
        content = b64d(t["k"]) == a1.k_ab and t["from"] == "Alice" and t["exp"] > time.time()
        opaque = False
        try:
            unseal(keys()["Alice"], a1.ticket, b"ticket")          # client khong doc duoc ticket
        except AuthError:
            opaque = True
        return fresh and content and opaque
    c.check("K_AB moi cho moi yeu cau; Ticket chi Bob mo duoc va chua {K_AB, Alice, exp}", 6, ticket_props)

    def stale_kdc_reply():
        """KDC gia tra loi voi nonce sai (replay phan hoi cu) -> client phai tu choi."""
        from client import SecureClient
        kp = free_ports(1)[0]
        k = keys()
        kab = os.urandom(32)

        def evil(sock):
            req = recv_msg(sock)
            tk = seal(k["Bob"], json.dumps({"k": b64e(kab), "from": "Alice", "exp": time.time() + 99}).encode(), b"ticket")
            rep = seal(k["Alice"], json.dumps({"nonce": req["nonce"] + 1, "to": "Bob", "k": b64e(kab),
                                               "ticket": b64e(tk)}).encode(), b"kdc-reply")
            send_msg(sock, {"type": "KDC_REP", "blob": b64e(rep)})
        s = make_server(kp, evil)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            cl = SecureClient("Alice", k["Alice"], kp, kp, verbose=False)
            try:
                cl.get_ticket("Bob")
            except AuthError:
                return cl.k_ab is None
            return False
        finally:
            s.shutdown()
            s.server_close()
    c.check("client kiem nonce R_A trong phan hoi KDC (chong replay phan hoi cu)", 5, stale_kdc_reply)

    def expired():
        st = Stack(lifetime=-1)
        a = st.client()
        try:
            a.connect("Bob")
        except RPCError:
            return True
        return False
    c.check("Ticket co han (sua loi Denning-Sacco): ticket het han bi Server tu choi", 4, expired)

    def forged():
        st = Stack()
        res = []
        for tk in (os.urandom(100), seal(keys()["Alice"], b'{"k":"AA==","from":"Alice","exp":9999999999}', b"ticket"),
                   seal(keys()["Bob"], b'{"k":"AA==","from":"Alice","exp":9999999999}', b"other")):
            s = st.raw()
            send_msg(s, {"type": "HELLO", "ticket": b64e(tk)})
            r = recv_msg(s)
            s.close()
            res.append(r.get("type") == "ERROR")
        return all(res)
    c.check("ticket gia / ma bang khoa khac / sai ngu canh bi tu choi", 4, forged)

    def challenge():
        st = Stack()
        a = st.client()
        a.get_ticket("Bob")
        s = st.raw()
        send_msg(s, {"type": "HELLO", "ticket": b64e(a.ticket)})      # ke nghe lay duoc ticket nhung khong co K_AB
        ch = recv_msg(s)
        send_msg(s, {"type": "RESPONSE", "blob": b64e(os.urandom(80))})
        r = recv_msg(s)
        s.close()
        # dap an dung nhung R_B - 1 sai cung bi tu choi
        s2 = st.raw()
        send_msg(s2, {"type": "HELLO", "ticket": b64e(a.ticket)})
        ch2 = recv_msg(s2)
        rb = json.loads(unseal(a.k_ab, b64d(ch2["blob"]), b"challenge"))["rb"]
        send_msg(s2, {"type": "RESPONSE", "blob": b64e(seal(a.k_ab, json.dumps({"rb_minus_1": rb}).encode(), b"response"))})
        r2 = recv_msg(s2)
        s2.close()
        return ch.get("type") == "CHALLENGE" and r.get("type") == "ERROR" and r2.get("type") == "ERROR"
    c.check("thu thach nonce R_B: khong co K_AB / tra loi sai R_B-1 deu bi tu choi", 4, challenge)

    def trace():
        st = Stack()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            a = st.client(verbose=True)
            a.connect("Bob")
            a.call("Write", "Balance", 500)
            for _ in range(100):                               # cho dong log cua server (thread khac) xuat hien
                if "Decrypted RPC Execution Successful" in buf.getvalue():
                    break
                time.sleep(0.05)
        out = buf.getvalue()
        pats = [r"\[CLIENT\] Requesting Session Key for Server_Bob from KDC \(Nonce R_A = \d+\)\.\.\.",
                r"\[KDC\] Ticket_Bob Generated \| Session Key K_AB Created\.",
                r"\[CLIENT\] Decrypted Response \| Ticket_Bob Forwarded to Server_Bob\.",
                r"\[SERVER\] Ticket_Bob Decrypted \| Nonce Challenge R_B = \d+ Verified\.",
                r"\[CLIENT\] Secure Channel Established with Server_Bob!",
                r"\[CLIENT\] Executing Secure RPC: Write\('Balance', 500\) \| Encrypted Payload \+ HMAC Sent\.",
                r"\[SERVER\] HMAC Verified OK \| Decrypted RPC Execution Successful\."]
        pos = [re.search(p, out) for p in pats]
        if not all(pos):
            return False
        at = [m.start() for m in pos]
        # thu tu bat buoc: chuoi client 0<1<2<4<5, chuoi server 3<6 (hai thread nen khong ep thu tu xen ke)
        return at[0] < at[1] < at[2] < at[4] < at[5] and at[3] < at[6] and at[2] < at[3] and at[5] < at[6] + 10**9
    c.check("trace console khop mau slide 40 (7 dong, dung thu tu)", 2, trace)


# ------------------------------------------------------------------ B. AES + HMAC (30)
def grade_crypto():
    c = Crit("AES encryption & HMAC channel security", 30)
    from aes import aes_cbc_decrypt, aes_cbc_encrypt
    from crypto import _derive, seal, unseal
    from errors import AuthError
    from wire import recv_msg, send_msg  # noqa: F401

    def vectors():
        k1 = bytes(range(16))
        a = aes_cbc_encrypt(k1, b"\x00" * 16, bytes.fromhex("00112233445566778899aabbccddeeff"))[:16] \
            == bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")                  # FIPS-197 C.1
        k2 = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
        iv = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
        pt = bytes.fromhex("6bc1bee22e409f96e93d7e117393172a" "ae2d8a571e03ac9c9eb76fac45af8e51")
        ct = aes_cbc_encrypt(k2, iv, pt)
        b = ct[:32] == bytes.fromhex("7649abac8119b246cee98e9b12e9197d" "5086cb9b507219ee95db113a917678b2")  # SP800-38A F.2.1
        return a and b and aes_cbc_decrypt(k2, iv, ct) == pt
    c.check("AES-128-CBC dung vector chuan FIPS-197 C.1 va NIST SP800-38A F.2.1", 5, vectors)

    def roundtrip():
        k, iv = os.urandom(16), os.urandom(16)
        for n in (0, 1, 15, 16, 17, 31, 32, 50):
            m = os.urandom(n)
            ct = aes_cbc_encrypt(k, iv, m)
            if len(ct) % 16 or aes_cbc_decrypt(k, iv, ct) != m or len(ct) <= n:
                return False
        return True
    c.check("CBC + PKCS#7: round-trip moi do dai (0..50 byte)", 4, roundtrip)

    def iv_random():
        k = os.urandom(32)
        s = {seal(k, b"same plaintext", b"ctx") for _ in range(20)}
        return len(s) == 20
    c.check("IV ngau nhien moi lan: cung ban ro -> ban ma khac nhau", 3, iv_random)

    def tamper_regions():
        k = os.urandom(32)
        blob = seal(k, b"transfer 500 to bob", b"ctx")
        assert unseal(k, blob, b"ctx") == b"transfer 500 to bob"
        for pos in (0, 15, 16, len(blob) - 33, len(blob) - 32, len(blob) - 1):    # IV, ct, tag
            bad = bytearray(blob)
            bad[pos] ^= 0x01
            try:
                unseal(k, bytes(bad), b"ctx")
                return False
            except AuthError:
                pass
        try:
            unseal(k, blob[:-1], b"ctx")
            return False
        except AuthError:
            return True
    c.check("HMAC-SHA256: lat 1 bit o IV / ciphertext / tag / cat bot deu bi phat hien (AuthError)", 5, tamper_regions)

    def wrong_key_ctx():
        k = os.urandom(32)
        blob = seal(k, b"x", b"ctx")
        for key, aad in ((os.urandom(32), b"ctx"), (k, b"other")):
            try:
                unseal(key, blob, aad)
                return False
            except AuthError:
                pass
        return True
    c.check("sai khoa hoac sai ngu canh (AAD) -> tu choi (chong dan cheo goi giua cac giai doan)", 3, wrong_key_ctx)

    def mac_first():
        k = os.urandom(32)
        blob = bytearray(seal(k, b"abcdefghijklmnop" * 2, b"ctx"))
        blob[20] ^= 0xFF
        try:
            unseal(k, bytes(blob), b"ctx")
        except AuthError as e:
            return "hmac" in str(e).lower()
        return False
    c.check("encrypt-then-MAC: kiem HMAC truoc khi giai ma (khong lo loi padding / padding oracle)", 3, mac_first)

    def wire_confidential_and_tamper():
        st = Stack()
        a = st.client()
        a.connect("Bob")
        a.call("Write", "Balance", 500)
        frame = a.last_frame
        hidden = b"Balance" not in frame and b"500" not in frame and b"Write" not in frame
        a.call("Write", "Secret", 777)
        bad = bytearray(a.last_frame)
        bad[-20] ^= 0x01
        a.sock.sendall(bytes(bad))
        r = recv_msg(a.sock)
        still = a.call("Read", "Balance") == 500
        return hidden and r.get("type") == "ERROR" and still
    c.check("tren day khong lo plaintext; goi bi sua -> Server tra ERROR, kenh van dung duoc", 4, wire_confidential_and_tamper)

    def key_sep():
        k = os.urandom(32)
        return _derive(k, b"enc") != _derive(k, b"mac") and _derive(k, b"enc") != k
    c.check("khoa ma hoa va khoa HMAC duoc tach rieng tu K_AB (key separation)", 3, key_sep)


# ------------------------------------------------------------------ C. Nonce replay mitigation (25)
def grade_replay():
    c = Crit("Nonce replay mitigation", 25)
    from crypto import b64d, unseal
    from errors import AuthError
    from server import SecureServer
    from wire import recv_msg

    def same_conn():
        st = Stack()
        a = st.client()
        a.connect("Bob")
        a.call("Write", "Balance", 500)
        a.sock.sendall(a.last_frame)
        r = recv_msg(a.sock)
        again = a.call("Read", "Balance") == 500
        c.state = again
        return r.get("type") == "ERROR" and "replay" in json.dumps(r).lower()
    c.check("replay nguyen goi RPC tren cung ket noi bi tu choi (REPLAY DETECTED)", 5, same_conn)
    c.check("sau khi tu choi replay, kenh van hoat dong binh thuong", 2, lambda: getattr(c, "state", False))

    def new_conn():
        st = Stack()
        a = st.client()
        a.connect("Bob")
        a.call("Write", "Balance", 500)
        old = a.last_frame
        a.connect("Bob")                                   # ket noi moi, cung ticket + K_AB
        a.sock.sendall(old)
        return recv_msg(a.sock).get("type") == "ERROR"
    c.check("replay sang ket noi/handshake moi (cung K_AB) van bi chan (cache nonce dung chung theo session)", 5, new_conn)

    def window():
        sv = SecureServer("Bob", os.urandom(32), window=30)
        now = 1000.0
        sv.check_fresh("s", "n1", now, now)
        res = []
        for ts, n in ((now - 31, "n2"), (now + 31, "n3")):
            try:
                sv.check_fresh("s", n, ts, now)
                res.append(False)
            except AuthError:
                res.append(True)
        try:
            sv.check_fresh("s", "n4", now - 29, now)       # trong cua so van hop le
            res.append(True)
        except AuthError:
            res.append(False)
        return all(res)
    c.check("timestamp: qua cu / tuong lai ngoai cua so bi tu choi, trong cua so thi chap nhan", 4, window)

    def nonce_unique():
        st = Stack()
        a = st.client()
        a.connect("Bob")
        seen = set()
        for i in range(25):
            a.call("Write", "k", i)
            body = json.loads(unseal(a.k_ab, b64d(json.loads(a.last_frame[4:].decode())["blob"]), b"rpc-req"))
            seen.add(body["nonce"])
            if len(str(body["nonce"])) < 32 and not isinstance(body["nonce"], int):
                return False
        n = next(iter(seen))
        bits = len(n) * 4 if isinstance(n, str) else n.bit_length()
        return len(seen) == 25 and bits >= 120
    c.check("nonce moi cho moi RPC, ngau nhien >= 128 bit (nam trong phan duoc HMAC)", 3, nonce_unique)

    def per_session():
        sv = SecureServer("Bob", os.urandom(32), window=30)
        now = 1000.0
        sv.check_fresh("sessA", "n", now, now)
        sv.check_fresh("sessB", "n", now, now)             # session khac: nonce doc lap
        try:
            sv.check_fresh("sessA", "n", now, now)
            return False
        except AuthError:
            return True
    c.check("cache nonce theo session: cung nonce o session khac khong bi chan nham", 3, per_session)

    def pruning():
        sv = SecureServer("Bob", os.urandom(32), window=30)
        for i in range(200):
            sv.check_fresh("s", f"n{i}", 1000.0, 1000.0)
        sv.check_fresh("s", "late", 5000.0, 5000.0)
        return len(sv.seen) <= 5
    c.check("cache nonce duoc don khi het cua so (bo nho khong tang vo han)", 2, pruning)

    def race():
        sv = SecureServer("Bob", os.urandom(32), window=30)
        ok, bad = [], []
        gate = threading.Barrier(40)

        def go():
            gate.wait()
            try:
                sv.check_fresh("s", "same", 1000.0, 1000.0)
                ok.append(1)
            except AuthError:
                bad.append(1)
        ts = [threading.Thread(target=go) for _ in range(40)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        return len(ok) == 1 and len(bad) == 39
    c.check("40 luong gui dong thoi cung nonce: dung 1 luong duoc chap nhan (kiem nonce an toan da luong)", 1, race)


# ------------------------------------------------------------------ D. Documentation & structure (10)
def grade_docs():
    c = Crit("Documentation & code structure", 10)
    files = ("aes.py", "crypto.py", "kdc.py", "server.py", "client.py", "wire.py", "errors.py", "config.py", "demo.py", "main.py")
    c.check("cau truc module tach bach (KDC / server / client / crypto / aes / wire ...)", 3,
            lambda: all(os.path.exists(os.path.join(HERE, f)) for f in files))
    try:
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            t = f.read().lower()
    except OSError:
        t = ""
    c.check("README: giao thuc (Needham-Schroeder, ticket co han / Denning-Sacco, nonce R_B, AES-CBC, HMAC-SHA256)", 3,
            lambda: all(k in t for k in ("needham", "denning", "ticket", "nonce", "aes-cbc", "hmac")))
    c.check("README: huong dan chay (main.py --demo/--test/--role) va cau truc file", 2,
            lambda: "main.py" in t and "--demo" in t and "--test" in t and "--role" in t and "kdc.py" in t)
    c.check("README: neu gioi han / luu y bao mat", 1, lambda: "giới hạn" in t or "limitation" in t)

    def demo_run():
        kp, sp = free_ports(2)
        p = subprocess.run([sys.executable, os.path.join(HERE, "main.py"), "--demo", "--kdc-port", str(kp),
                            "--server-port", str(sp)], cwd=HERE, capture_output=True, text=True, timeout=90)
        return p.returncode == 0 and "REPLAY" in p.stdout.upper() and "Tất cả tấn công đều bị chặn" in p.stdout
    c.check("main.py --demo (KDC + Server la process rieng): handshake + 5 kich ban tan cong deu bi chan", 1, demo_run)


def main() -> int:
    t0 = time.time()
    for fn, nm, mx in ((grade_kdc, "KDC handshake & ticket generation", 35),
                       (grade_crypto, "AES encryption & HMAC channel security", 30),
                       (grade_replay, "Nonce replay mitigation", 25),
                       (grade_docs, "Documentation & code structure", 10)):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {nm} :: bo cham gap loi: {type(e).__name__}: {e}", flush=True)
            if not any(x.name == nm for x in CRITERIA):
                Crit(nm, mx)
        finally:
            for st in _stacks:
                st.close()
            _stacks.clear()
    print("\n--- Tong ket ---")
    total = 0
    for cr in CRITERIA:
        total += cr.score
        print(f"{cr.name}: {cr.score}/{cr.max}")
    with open(os.path.join(HERE, "grade_result.json"), "w", encoding="utf-8") as f:
        json.dump({"criteria": [{"name": c.name, "max": c.max, "score": c.score, "checks": c.checks} for c in CRITERIA],
                   "total": total, "seconds": round(time.time() - t0, 1)}, f, ensure_ascii=False, indent=2)
    print(f"TOTAL SCORE: {total}/100")
    return 0


if __name__ == "__main__":
    sys.exit(main())
