#!/usr/bin/env python3
"""Bo cham tu dong Lab 10 - Secure Group Multicast & ABAC (stdlib; `cryptography` neu co, neu khong dung AES-GCM thuan Python cua lab).

Chay:  python3 grade.py          (hoac ./run_grader.sh)
Rubric (Lecture 10, slide 40): LKH binary tree & rekeying 35 | AES multicast encryption/decryption 30 |
ABAC policy engine 25 | Code structure & design report 10.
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
import datetime as dt
import hashlib
import io
import json
import os
import random
import re
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA: list = []
_cleanup: list = []

T = dt.time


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


def free_port() -> int:
    for _ in range(300):
        p = random.randint(20000, 60000)
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    raise RuntimeError("khong co cong trong")


def lk(m: int) -> bytes:
    return hashlib.sha256(f"grader-leaf-{m}".encode()).digest()


def new_tree(cap, members):
    from lkh_tree import LKHTree
    t = LKHTree(cap, lk)
    t.bootstrap(list(members))
    return t


def holder(t, m):
    from key_holder import KeyHolder
    h = KeyHolder(t.leaf_of[m], lk(m))
    h.apply_blocks(t.epoch, t.path_blocks(m))
    return h


def tree_key_set(t):
    return {k for _, k in t.keys.values()}


class Net:
    """KeyServer that + GroupClient qua TCP that."""

    def __init__(self, cap=4, roles=None, boot=(1, 2, 3), now=T(10, 0)):
        from key_server import KeyServer, serve
        self.roles = roles or {1: "Publisher", 2: "Subscriber", 3: "Subscriber", 4: "Subscriber"}
        self.srv = KeyServer(cap, self.roles, verbose=False)
        self.srv.clock = lambda: now
        self.srv.bootstrap(list(boot))
        self.port = free_port()
        self.tcp = serve(self.srv, self.port)
        self.clients = {}
        _cleanup.append(self)

    def client(self, i):
        from group_client import GroupClient
        c = GroupClient(i, self.port, verbose=False)
        self.clients[i] = c
        return c

    def close(self):
        for c in self.clients.values():
            with contextlib.suppress(Exception):
                c.sock.close()
        with contextlib.suppress(Exception):
            self.tcp.shutdown()
            self.tcp.server_close()


# ------------------------------------------------------------------ A. LKH tree & rekeying (35)
def grade_lkh():
    c = Crit("LKH binary tree & rekeying logic", 35)
    from key_holder import KeyHolder  # noqa: F401
    from lkh_tree import LKHTree

    def init8():
        t = new_tree(8, range(1, 9))
        h = holder(t, 5)
        return (t.h == 3 and len(h.keys) == 4 and h.root() == t.root()
                and all(len(k) == 32 for _, k in t.keys.values()) and len(t.keys) == 7)
    c.check("khoi tao N=8: h=3, moi thanh vien giu h+1=4 khoa (leaf + 3 khoa duong di), cung root, khoa 256-bit", 4, init8)

    def pow2():
        try:
            LKHTree(6, lk)
            return False
        except ValueError:
            return LKHTree(2, lk).h == 1
    c.check("capacity phai la luy thua cua 2", 2, pow2)

    def join_blocks():
        t = new_tree(8, [1, 2, 4, 5, 6, 7, 8])
        old_root = t.root()
        res = t.join(3)
        return (len(res["broadcast"]) == 3 and len(res["unicast"]) == 3 and res["rekey_node"] == t.path(res["leaf"])[0]
                and t.root() != old_root and res["epoch"] == 1)
    c.check("JOIN N=8: h=3 khoi broadcast (duoi khoa cu) + h khoi unicast (duoi khoa la cua nguoi moi); khoa duong di doi", 5, join_blocks)

    def leave_bound():
        t = new_tree(8, range(1, 9))
        res = t.leave(7)
        h = t.h
        t2 = new_tree(1024, range(1, 1025))
        r2 = t2.leave(1)
        t3 = new_tree(1024, range(2, 1025))
        j3 = t3.join(1)
        return (len(res["blocks"]) <= 2 * h and len(res["blocks"]) == 2 * h - 1
                and len(r2["blocks"]) == 19 and len(j3["broadcast"]) == 10)
    c.check("LEAVE: <= d*h = 2h khoi (thuc te 2h-1 = 5 cho N=8, 19 cho N=1024); JOIN N=1024 = 10 khoi", 5, leave_bound)

    def scaling():
        out = []
        for n in (8, 16, 64, 256, 1024):
            t = new_tree(n, range(1, n + 1))
            out.append((n, len(t.leave(1)["blocks"]), t.h))
        return all(b <= 2 * h for _, b, h in out) and out[-1][1] < out[0][1] * 4 and out[-1][1] < 1023 / 20
    c.check("chi phi rekey O(log N): N tang 128 lan nhung so khoi chi tang tuyen tinh theo h (khong phai N-1)", 4, scaling)

    def properties():
        rng = random.Random(4242)
        cap = 16
        t = LKHTree(cap, lk)
        t.bootstrap(rng.sample(range(1, cap + 1), 6))
        members = {m: holder(t, m) for m in t.leaf_of}
        ghosts = []
        for _ in range(150):
            outside = [i for i in range(1, cap + 1) if i not in members]
            if members and (not outside or rng.random() < 0.5):
                m = rng.choice(list(members))
                res = t.leave(m)
                ghosts.append(members.pop(m))
                for h in list(members.values()) + ghosts:     # ke nghe len thay moi rekey
                    h.apply_blocks(res["epoch"], res["blocks"])
            else:
                m = rng.choice(outside)
                before = {k for ver in [t.keys] for _, k in ver.values()} | {k for g in ghosts for _, k in g.keys.values()}
                res = t.join(m)
                for h in list(members.values()) + ghosts:
                    h.apply_blocks(res["epoch"], res["broadcast"])
                nh = KeyHolder_(res, m)
                members[m] = nh
                if {k for n, (_, k) in nh.keys.items() if n != res["leaf"]} & before:
                    return False                              # nguoi moi nam khoa cu
            ghosts = [g for g in ghosts if g.leaf not in t.member_at]
            cur = t.keys.get(1)
            if any(mem.keys.get(1) != cur for mem in members.values()):
                return False                                  # thanh vien hien tai phai co root moi nhat
            cur_keys = tree_key_set(t)
            for g in ghosts:
                if {k for n, (_, k) in g.keys.items() if n < cap} & cur_keys:
                    return False                              # nguoi da roi nam khoa hien hanh
        return True

    def KeyHolder_(res, m):
        from key_holder import KeyHolder
        nh = KeyHolder(res["leaf"], lk(m))
        nh.apply_blocks(res["epoch"], res["unicast"])
        return nh
    c.check("200 thao tac JOIN/LEAVE ngau nhien: thanh vien luon co root moi nhat; nguoi roi / nguoi moi khong nam khoa khong duoc phep", 5, properties)

    def leaver_secrecy():
        t = new_tree(8, range(1, 9))
        h7 = holder(t, 7)
        res = t.leave(7)
        h7.apply_blocks(res["epoch"], res["blocks"])
        cur = tree_key_set(t)
        remaining_ok = all(holder_after(t, m).root() == t.root() for m in t.leaf_of)
        held = {k for n, (_, k) in h7.keys.items() if n < 8}
        return not (held & cur) and h7.root() != t.root() and remaining_ok

    def holder_after(t, m):
        from key_holder import KeyHolder
        h = KeyHolder(t.leaf_of[m], lk(m))
        h.apply_blocks(t.epoch, t.path_blocks(m))
        return h
    c.check("nguoi roi (Client_7) co replay moi goi rekey van khong hoc duoc khoa moi (leave secrecy)", 5, leaver_secrecy)

    def joiner_secrecy():
        t = new_tree(8, [1, 2, 4, 5, 6, 7, 8])
        old = tree_key_set(t)
        res = t.join(3)
        nh = KeyHolder_(res, 3)
        held = {k for n, (_, k) in nh.keys.items() if n != res["leaf"]}
        return held and not (held & old) and nh.root() == t.root()
    c.check("nguoi moi vao (Client_3) khong nam khoa cu nao, chi nhan khoa moi (join secrecy)", 4, joiner_secrecy)

    def forged():
        t = new_tree(4, [1, 2, 3])
        h = holder(t, 1)
        res = t.join(4)
        h.apply_blocks(res["epoch"], res["broadcast"])
        root = h.keys[1]
        again = h.apply_blocks(res["epoch"], res["broadcast"])
        bad = [dict(b, blob=__import__("crypto").b64e(os.urandom(60))) for b in res["broadcast"]]
        return again == 0 and h.keys[1] == root and h.apply_blocks(res["epoch"] + 1, bad) == 0
    c.check("khoi rekey replay / gia mao bi bo qua (chi nhan version khoa moi hon)", 1, forged)


# ------------------------------------------------------------------ B. AES-256-GCM multicast (30)
def grade_aes():
    c = Crit("AES multicast encryption & decryption", 30)
    from crypto import InvalidTag, AESGCM, b64d, b64e, gcm_decrypt, gcm_encrypt, leaf_key_from_secret, make_mac
    from key_holder import KeyHolder, encrypt_mcast

    def gcm_basic():
        k = os.urandom(32)
        blobs = [gcm_encrypt(k, b"aad", b"hello") for _ in range(30)]
        nonces = {b[:12] for b in blobs}
        std = AESGCM(k).decrypt(blobs[0][:12], blobs[0][12:], b"aad") == b"hello"      # dinh dang chuan nonce||ct||tag
        rt = gcm_decrypt(k, b"aad", blobs[0]) == b"hello"
        return std and rt and len(nonces) == 30 and len(blobs[0]) == 12 + 5 + 16
    c.check("AES-256-GCM chuan: nonce 96-bit ngau nhien moi lan (nonce||ct||tag 16B), dung duoc voi AESGCM goc", 6, gcm_basic)

    def gcm_tamper():
        k = os.urandom(32)
        b = gcm_encrypt(k, b"aad", b"top secret")
        for pos in (0, 12, len(b) - 1):
            bad = bytearray(b)
            bad[pos] ^= 1
            try:
                gcm_decrypt(k, b"aad", bytes(bad))
                return False
            except InvalidTag:
                pass
        try:
            gcm_decrypt(k, b"other-aad", b)
            return False
        except InvalidTag:
            pass
        try:
            gcm_decrypt(os.urandom(32), b"aad", b)
            return False
        except InvalidTag:
            return True
    c.check("lat 1 bit nonce/ciphertext/tag, sai AAD, sai khoa -> InvalidTag (xac thuc GCM)", 4, gcm_tamper)

    def key_sizes():
        t = new_tree(8, range(1, 9))
        return (len(leaf_key_from_secret(b"x")) == 32 and all(len(k) == 32 for _, k in t.keys.values())
                and len(t.root()[1]) == 32)
    c.check("khoa la hoa 256-bit (root, khoa nut, khoa la)", 3, key_sizes)

    def member_decrypt_and_aad():
        t = new_tree(8, range(1, 9))
        h = holder(t, 3)
        msg = encrypt_mcast(t, 1, "xin chao nhom")
        ok = h.decrypt_mcast(msg) == b"xin chao nhom" and "xin chao" not in json.dumps(msg)
        swapped = dict(msg, sender=2)
        epoch = dict(msg, epoch=msg["epoch"] + 1)
        return ok and h.decrypt_mcast(swapped) is None and h.decrypt_mcast(epoch) is None
    c.check("multicast ma hoa duoi root key: thanh vien giai ma duoc, plaintext khong lo, AAD gan epoch/sender", 4, member_decrypt_and_aad)

    def stale_version():
        t = new_tree(8, range(1, 8))
        h = holder(t, 1)
        t.join(8)                                             # root doi, h chua nhan rekey
        msg = encrypt_mcast(t, 2, "m")
        return h.decrypt_mcast(msg) is None
    c.check("holder khong giu root moi (chua nhan rekey) -> khong giai ma duoc (tra None, khong crash)", 3, stale_version)

    def e2e_secrecy():
        n = Net()
        cs = {i: n.client(i) for i in (1, 2, 3, 4)}
        for i in (1, 2, 3):
            if not cs[i].join():
                return False
        if not cs[1].send("hello")[0]:
            return False
        cs[2].wait_inbox(1)
        old = n.srv.wire[-1]
        if not cs[4].join():
            return False
        cs[1].wait_epoch(1)
        joiner_blind = cs[4].try_decrypt(old) is None             # nguoi moi khong doc duoc tin cu
        cs[1].send("after join")
        cs[4].wait_inbox(1)
        joiner_new = cs[4].inbox and cs[4].inbox[-1][1] == "after join"
        n_blocks = cs[3].leave()
        for i in (1, 2, 4):
            cs[i].wait_epoch(2)
        cs[1].send("after leave")
        new = n.srv.wire[-1]
        for i in (2, 4):
            cs[i].wait_inbox(2 if i == 4 else 3)
        leaver_blind = cs[3].try_decrypt(new) is None             # nguoi roi khong doc duoc tin moi
        stay = all(cs[i].try_decrypt(new) == "after leave" for i in (1, 2, 4))
        return joiner_blind and joiner_new and leaver_blind and stay and n_blocks >= 1
    c.check("qua TCP that: nguoi roi khong doc duoc tin MOI, nguoi moi khong doc duoc tin CU, nguoi o lai doc duoc", 6, e2e_secrecy)

    def command_auth():
        from group_client import GroupClient
        from wire import recv_msg, send_msg
        n = Net()
        s = socket.create_connection(("127.0.0.1", n.port), timeout=5)
        send_msg(s, {"type": "JOIN", "id": 4, "nonce": "abc", "mac": "00" * 32})
        forged = recv_msg(s).get("type") == "ERROR"
        s.close()
        gc = GroupClient(4, n.port, verbose=False)
        cmd = gc._signed("JOIN")
        s1 = socket.create_connection(("127.0.0.1", n.port), timeout=5)
        send_msg(s1, cmd)
        first = recv_msg(s1).get("type") == "JOIN_OK"
        s2 = socket.create_connection(("127.0.0.1", n.port), timeout=5)
        send_msg(s2, cmd)                                          # replay lenh JOIN da ky
        second = recv_msg(s2).get("type") == "ERROR"
        s1.close()
        s2.close()
        return forged and first and second and make_mac(lk(1), "JOIN", 1, "n") != make_mac(lk(2), "JOIN", 1, "n")
    c.check("Key Server xac thuc lenh (HMAC bang khoa la): lenh gia mao / replay nonce bi tu choi", 3, command_auth)

    def blocks_under_child():
        t = new_tree(8, range(1, 9))
        hs = {m: holder(t, m) for m in t.leaf_of if m != 7}
        leaf7 = t.leaf_of[7]
        res = t.leave(7)
        held = {(n, v) for h in hs.values() for n, (v, _) in h.keys.items()}
        produced = {(b["node"], b["ver"]) for b in res["blocks"]}        # khoa moi cung dot rekey (day chuyen bottom-up)
        usable = all((b["under"], b["under_ver"]) in held | produced for b in res["blocks"])
        return usable and all(b["under"] != leaf7 for b in res["blocks"])
    c.check("moi khoi rekey ma hoa duoi khoa con ma thanh vien o lai giu (hoac khoa moi cung dot); khong khoi nao ma duoi khoa nguoi roi", 1, blocks_under_child)


# ------------------------------------------------------------------ C. ABAC (25)
def grade_abac():
    c = Crit("ABAC policy engine evaluation", 25)
    from abac import ABACPolicy, Request, Rule, default_policy
    pol = default_policy()
    pub, sub = {"role": "Publisher"}, {"role": "Subscriber"}

    def ev(subject, action, t, p=None):
        return (p or pol).evaluate(Request(subject, action, t))[0]

    c.check("ALLOW: Publisher + multicast trong gio lam viec (10:00)", 3, lambda: ev(pub, "multicast", T(10, 0)) is True)
    c.check("bien thoi gian inclusive: 08:00 va 18:00 ALLOW; 07:59, 18:01, 18:00:01 DENY", 5,
            lambda: ev(pub, "multicast", T(8, 0)) and ev(pub, "multicast", T(18, 0))
            and not ev(pub, "multicast", T(7, 59)) and not ev(pub, "multicast", T(18, 1))
            and not ev(pub, "multicast", T(18, 0, 1)) and not ev(pub, "multicast", T(7, 59, 59)))
    c.check("Role khac Publisher (Subscriber / thieu role) bi DENY", 3,
            lambda: not ev(sub, "multicast", T(10, 0)) and not ev({}, "multicast", T(10, 0)))
    c.check("Action khac 'multicast' (vd. delete) bi DENY", 2, lambda: not ev(pub, "delete", T(10, 0)))
    c.check("deny-by-default: khong co rule -> DENY", 2, lambda: not ev(pub, "multicast", T(10, 0), ABACPolicy([])))

    def deny_wins():
        deny = Rule("blacklist", "DENY", lambda q: q.subject.get("id") == 9)
        p2 = ABACPolicy(pol.rules + [deny])
        ok, why = p2.evaluate(Request({"role": "Publisher", "id": 9}, "multicast", T(10, 0)))
        ok2 = p2.evaluate(Request({"role": "Publisher", "id": 1}, "multicast", T(10, 0)))[0]
        p3 = ABACPolicy([deny] + pol.rules)                      # thu tu rule khong quan trong
        return (not ok) and "blacklist" in why and ok2 and not p3.evaluate(
            Request({"role": "Publisher", "id": 9}, "multicast", T(10, 0)))[0]
    c.check("DENY thang ALLOW (khong phu thuoc thu tu rule); ly do ghi ten rule", 3, deny_wins)

    def result_shape():
        r = pol.evaluate(Request(pub, "multicast", T(10, 0)))
        return isinstance(r, tuple) and len(r) == 2 and isinstance(r[0], bool) and isinstance(r[1], str) and r[1]
    c.check("evaluate tra (bool, ly_do) de ghi log", 1, result_shape)

    def integrated():
        n = Net(now=T(10, 0))
        p, s = n.client(1), n.client(2)
        p.join()
        s.join()
        before = len(n.srv.wire)
        denied_sub = s.send("sub gui") [0] is False
        n.srv.clock = lambda: T(22, 0)
        denied_late = p.send("tre") [0] is False
        no_leak = len(n.srv.wire) == before                       # chan truoc khi phat: khong co MCAST nao
        n.srv.clock = lambda: T(18, 0)
        ok_edge = p.send("dung 18:00")[0] is True
        return denied_sub and denied_late and no_leak and ok_edge and len(n.srv.wire) == before + 1
    c.check("tich hop Key Server: Subscriber / Publisher ngoai gio bi chan truoc khi phat (khong co goi MCAST); 18:00 duoc phep", 4, integrated)

    def clock_attr():
        n = Net(now=T(7, 0))
        p = n.client(1)
        p.join()
        a = p.send("x")[0]
        n.srv.clock = lambda: T(8, 0)
        b = p.send("y")[0]
        return a is False and b is True
    c.check("thuoc tinh Time lay tu dong ho cua server (co the tiem), doi gio -> ket qua doi", 1, clock_attr)

    def trace():
        n = Net()
        p = n.client(1)
        p.join()
        buf = io.StringIO()
        n.srv.verbose = True
        with contextlib.redirect_stdout(buf):
            p.send("hi")
            time.sleep(0.2)
        out = buf.getvalue()
        return "[ABAC_ENGINE] Policy Evaluation PASSED -> Multicast Delivered." in out
    c.check("trace '[ABAC_ENGINE] Policy Evaluation PASSED -> Multicast Delivered.'", 1, trace)


# ------------------------------------------------------------------ D. Code structure & design report (10)
def grade_docs():
    c = Crit("Code structure & design report", 10)
    files = ("config.py", "crypto.py", "wire.py", "lkh_tree.py", "key_holder.py", "abac.py", "key_server.py",
             "group_client.py", "roles.py", "demo.py", "main.py")
    c.check("cau truc module tach bach (cay LKH / holder / ABAC / key server / client / crypto / wire)", 3,
            lambda: all(os.path.exists(os.path.join(HERE, f)) for f in files))
    try:
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            t = f.read().lower()
    except OSError:
        t = ""
    c.check("README: huong dan chay (main.py --demo/--test/--role) va bang file", 1,
            lambda: "main.py" in t and "--demo" in t and "--test" in t and "--role" in t and "key_server.py" in t)
    c.check("README: giai thich LKH, AES-256-GCM, ABAC, secrecy, so khoi rekey (2h-1 / d*h)", 2,
            lambda: all(k in t for k in ("lkh", "aes-256-gcm", "abac", "2h", "d·h")) or
            all(k in t for k in ("lkh", "aes-256-gcm", "abac", "2h", "d*h")))
    c.check("README: neu gioi han", 1, lambda: "giới hạn" in t or "limitation" in t)

    def demo_trace():
        port = free_port()
        p = subprocess.run([sys.executable, os.path.join(HERE, "main.py"), "--demo", "--port", str(port)],
                           cwd=HERE, capture_output=True, text=True, timeout=90)
        o = p.stdout
        pats = [r"\[KEY_SERVER\] LKH Binary Tree Initialized \(N=8 Members, Height h=3\)\.",
                r"\[CLIENT_3\] Joining Group\.\.\. LKH Rekey Sent: 3 Encrypted Blocks\.",
                r"\[KEY_SERVER\] Multicast Dispatch: AES-256 Payload Encrypted under Root Key K_0\.",
                r"\[CLIENT_7\] Leaving Group\.\.\. Executing Backward Secrecy Rekey\.",
                r"\[KEY_SERVER\] Generated \d+ Rekey Blocks \(d\*h = 2\*3[^)]*\)\. Revoked Client_7\.",
                r"\[CLIENT_1\] Received Rekey Msg -> Updated Path Keys to Root Key K_0_New\.",
                r"\[ABAC_ENGINE\] Policy Evaluation PASSED -> Multicast Delivered\."]
        return p.returncode == 0 and all(re.search(x, o) for x in pats) and "FAIL" not in o
    c.check("main.py --demo (exit 0): trace khop mau slide 39 va moi [VERIFY] deu OK", 3, demo_trace)


def main() -> int:
    t0 = time.time()
    for fn, nm, mx in ((grade_lkh, "LKH binary tree & rekeying logic", 35),
                       (grade_aes, "AES multicast encryption & decryption", 30),
                       (grade_abac, "ABAC policy engine evaluation", 25),
                       (grade_docs, "Code structure & design report", 10)):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {nm} :: bo cham gap loi: {type(e).__name__}: {e}", flush=True)
            if not any(x.name == nm for x in CRITERIA):
                Crit(nm, mx)
        finally:
            for n in _cleanup:
                with contextlib.suppress(Exception):
                    n.close()
            _cleanup.clear()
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
