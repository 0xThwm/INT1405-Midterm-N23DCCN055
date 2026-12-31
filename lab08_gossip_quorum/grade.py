#!/usr/bin/env python3
"""Bo cham tu dong Lab 08 (stdlib only). Chay: python3 grade.py"""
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
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

_clusters: list = []
RESULTS: list = []


# ----------------------------------------------------------------- helpers
def free_base(n=5):
    for _ in range(200):
        base = random.randint(20000, 60000)
        socks = []
        try:
            for i in range(n):
                s = socket.socket()
                s.bind(("127.0.0.1", base + i))
                socks.append(s)
            return base
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise RuntimeError("khong tim duoc cong trong")


class Cluster:
    def __init__(self, interval):
        self.base = free_base()
        self.interval = interval
        self.dir = tempfile.mkdtemp(prefix="lab08g_")
        self.procs = {}
        _clusters.append(self)
        for i in range(1, 6):
            self.start(i)
        end = time.time() + 12
        while time.time() < end:
            if all(self.dump(i) is not None for i in range(1, 6)):
                return
            time.sleep(0.2)
        raise RuntimeError("replica khong khoi dong")

    def start(self, i):
        log = open(os.path.join(self.dir, f"s{i}.log"), "ab")
        self.procs[i] = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "main.py"), "--replica", str(i),
             "--base-port", str(self.base), "--gossip-interval", str(self.interval)],
            stdout=log, stderr=subprocess.STDOUT, cwd=HERE, start_new_session=True)
        log.close()

    def kill(self, i):
        p = self.procs.get(i)
        if p and p.poll() is None:
            with contextlib.suppress(Exception):
                os.killpg(p.pid, signal.SIGKILL)
            with contextlib.suppress(Exception):
                p.wait(timeout=5)

    def wait_up(self, i, t=8):
        end = time.time() + t
        while time.time() < end:
            if self.dump(i) is not None:
                return True
            time.sleep(0.2)
        return False

    def rpc(self, i, msg):
        from transport import rpc
        from config import port_of
        return rpc(port_of(i, self.base), msg, timeout=1.5)

    def dump(self, i):
        r = self.rpc(i, {"op": "DUMP"})
        return r["state"] if r and r.get("ok") else None

    def ver(self, i, key):
        d = self.dump(i)
        return None if d is None else d.get(key, {}).get("version", 0)

    def client(self, verbose=False):
        from client import QuorumClient
        return QuorumClient(base_port=self.base, verbose=verbose)

    def log(self, i):
        try:
            with open(os.path.join(self.dir, f"s{i}.log"), errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def close(self):
        for i in list(self.procs):
            self.kill(i)
        shutil.rmtree(self.dir, ignore_errors=True)


def cleanup():
    for c in _clusters:
        with contextlib.suppress(Exception):
            c.close()
    _clusters.clear()


def wait_for(pred, timeout, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if pred():
                return True
        except Exception:
            pass
        time.sleep(step)
    return False


class Crit:
    def __init__(self, name, mx):
        self.name, self.max, self.checks = name, mx, []
        RESULTS.append(self)

    def check(self, desc, pts, fn):
        ok, note = False, ""
        try:
            r = fn()
            ok = bool(r)
        except Exception as e:  # noqa
            note = f" [{type(e).__name__}: {e}]"
        got = pts if ok else 0
        self.checks.append({"desc": desc, "max": pts, "score": got, "passed": ok})
        print(f"[{'PASS' if ok else 'FAIL'}] {self.name} :: {desc}{note} (+{got}/{pts})", flush=True)

    @property
    def score(self):
        return sum(c["score"] for c in self.checks)


def raises(exc, fn):
    try:
        fn()
    except exc:
        return True
    return False


# ----------------------------------------------------------------- criteria
def grade_gifford():
    from store import validate_quorum
    from client import QuorumError
    cr = Crit("Gifford quorum voting", 35)

    def accepts():
        for a in [(5, 3, 3), (7, 3, 5), (5, 1, 5), (5, 5, 3), (3, 2, 2)]:
            validate_quorum(*a)
        return True
    cr.check("validate_quorum chap nhan cau hinh hop le", 3, accepts)
    cr.check("tu choi NR+NW<=N (5,2,3)", 3, lambda: raises(ValueError, lambda: validate_quorum(5, 2, 3)))
    cr.check("tu choi NW<=N/2 du NR+NW>N (5,4,2)", 3, lambda: raises(ValueError, lambda: validate_quorum(5, 4, 2)))
    cr.check("tu choi gia tri ngoai [1,N] (5,0,5),(5,3,6)", 2,
             lambda: raises(ValueError, lambda: validate_quorum(5, 0, 5)) and
             raises(ValueError, lambda: validate_quorum(5, 3, 6)))

    A = Cluster(3600)  # gossip tat thuc te -> quan sat duoc trang thai stale
    c = A.client()
    buf = io.StringIO()
    cv = A.client(verbose=True)
    holder = {}

    def w1():
        with contextlib.redirect_stdout(buf):
            holder["v"] = cv.write("user1", "Bob", nw=3, nr=3, prefer=[1, 2, 3])
        return holder["v"] == 1
    cr.check("write NW=3 tra Ver 1", 4, w1)
    out = buf.getvalue()
    cr.check("trace: [CLIENT] Write ... (NW=3) va '[S1] Write ACK Ver 1 | [S2] ... | [S3] ...'", 3,
             lambda: "[CLIENT] Write key='user1' val='Bob' (NW=3)" in out and
             "[S1] Write ACK Ver 1 | [S2] Write ACK Ver 1 | [S3] Write ACK Ver 1" in out)
    cr.check("S1-S3 co Ver 1, S4,S5 stale Ver 0", 3,
             lambda: [A.ver(i, "user1") for i in range(1, 6)] == [1, 1, 1, 0, 0])
    cr.check("read NR=3 tren {S3,S4,S5} van thay Bob (giao tai S3)", 4,
             lambda: c.read("user1", nr=3, nw=3, prefer=[3, 4, 5]) == "Bob")

    def hi():
        v = c.write("user1", "Carol", nw=3, nr=3, prefer=[3, 4, 5])
        if v != 2:
            return False
        # S1,S2 con Ver 1 (stale); doc {S1,S2,S3} phai lay Ver 2 tu S3
        return c.read("user1", nr=3, nw=3, prefer=[1, 2, 3]) == "Carol"
    cr.check("version tang (max+1) va read lay version CAO NHAT khi replica bat dong bo", 4, hi)
    cr.check("write voi cau hinh sai (NW=2,N=5) bi tu choi, khong ghi", 2,
             lambda: raises(ValueError, lambda: c.write("bad", "x", nw=2, nr=4)) and A.ver(1, "bad") == 0)
    cr.check("read voi cau hinh sai (NR=2,NW=3) bi tu choi", 1,
             lambda: raises(ValueError, lambda: c.read("user1", nr=2, nw=3)))
    A.kill(4)
    A.kill(5)

    def tol():
        v = c.write("user2", "Dan", nw=3, nr=3)
        return v == 1 and c.read("user2", nr=3, nw=3) == "Dan"
    cr.check("2 node chet (N-NW=2): write va read quorum van thanh cong", 5, tol)
    A.kill(3)
    cr.check("3 node chet: write NW=3 bi tu choi (QuorumError)", 2,
             lambda: raises(QuorumError, lambda: c.write("user3", "x", nw=3, nr=3)))
    cr.check("3 node chet: read NR=3 bi tu choi (QuorumError)", 1,
             lambda: raises(QuorumError, lambda: c.read("user2", nr=3, nw=3)))
    A.close()


def grade_antientropy():
    cr = Crit("Anti-entropy sync", 30)
    from config import GOSSIP_INTERVAL
    cr.check("khoang gossip mac dinh = 2 giay", 2, lambda: GOSSIP_INTERVAL == 2.0)

    A = Cluster(3600)
    e = lambda v, t=False, val="x": {"value": val, "version": v, "is_tombstone": t}

    def push():
        r = A.rpc(4, {"op": "GOSSIP", "state": {"k1": e(1, val="Bob")}})
        d = A.dump(4)
        return r and r["ok"] and d.get("k1", {}).get("version") == 1
    cr.check("PUSH: GOSSIP day entry moi vao node stale S4", 5, push)

    def pull():
        A.rpc(5, {"op": "PUT", "key": "only5", "value": "z", "version": 3, "tombstone": False})
        r = A.rpc(5, {"op": "GOSSIP", "state": {"k1": e(1, val="Bob")}})
        return "only5" in r["state"] and r["state"]["only5"]["version"] == 3 and "k1" not in r["state"]
    cr.check("PULL: phan hoi chi chua entry peer co MOI hon (hai chieu)", 5, pull)

    def noreg():
        A.rpc(4, {"op": "PUT", "key": "k2", "value": "new", "version": 5, "tombstone": False})
        A.rpc(4, {"op": "GOSSIP", "state": {"k2": e(2, val="old")}})
        return A.dump(4)["k2"]["version"] == 5 and A.dump(4)["k2"]["value"] == "new"
    cr.check("khong ghi de version cao bang version thap", 4, noreg)
    A.close()

    B = Cluster(0.3)
    c = B.client()
    cv = B.client(verbose=True)
    buf = io.StringIO()

    def conv():
        with contextlib.redirect_stdout(buf):
            cv.write("user1", "Bob", nw=3, nr=3, prefer=[1, 2, 3])
        return wait_for(lambda: all(B.ver(i, "user1") == 1 for i in range(1, 6)), 20)
    cr.check("gossip lan Write tu {S1,S2,S3} sang S4,S5 (hoi tu Ver 1)", 6, conv)
    cr.check("gia tri hoi tu dung tren moi node", 2,
             lambda: all(B.dump(i)["user1"]["value"] == "Bob" for i in range(1, 6)))
    logs = "".join(B.log(i) for i in range(1, 6))
    cr.check("trace '[GOSSIP] Sx initiates Push-Pull Anti-Entropy with Sy...'", 2,
             lambda: re.search(r"\[GOSSIP\] S[1-5] initiates Push-Pull Anti-Entropy with S[1-5]\.\.\.", logs))
    cr.check("trace \"[Sx] Memory State Updated -> key='user1' val='Bob' (Ver 1)\"", 2,
             lambda: re.search(r"\[S[1-5]\] Memory State Updated -> key='user1' val='Bob' \(Ver 1\)", logs))

    def noself():
        for m in re.finditer(r"\[GOSSIP\] S(\d) initiates Push-Pull Anti-Entropy with S(\d)", logs):
            if m.group(1) == m.group(2):
                return False
        return bool(re.search(r"initiates", logs))
    cr.check("peer chon ngau nhien khac chinh minh", 1, noself)

    def rejoin():
        B.kill(5)
        c.write("user5", "V1", nw=3, nr=3, prefer=[1, 2, 3])
        B.start(5)
        if not B.wait_up(5):
            return False
        return wait_for(lambda: B.ver(5, "user5") == 1, 20)
    cr.check("node chet roi khoi dong lai (mat state) duoc gossip sync lai", 4, rejoin)

    def dead_peer():
        B.kill(2)
        c.write("user6", "V", nw=3, nr=3, prefer=[1, 3, 4])
        return wait_for(lambda: all(B.ver(i, "user6") == 1 for i in (1, 3, 4, 5)), 20)
    cr.check("peer chet khong lam sap gossip thread cua cac node con lai", 1, dead_peer)
    B.close()


def grade_tombstone():
    from store import Store
    cr = Crit("Tombstone handling", 25)
    live = lambda v: {"value": "x", "version": v, "is_tombstone": False}
    tomb = lambda v: {"value": None, "version": v, "is_tombstone": True}

    def st1():
        a = Store()
        a.put("k", live(1))
        a.put("k", tomb(2))
        return a.get("k")["is_tombstone"] and a.get("k")["version"] == 2
    cr.check("Store: tombstone Ver 2 thay the gia tri Ver 1", 3, st1)

    def st2():
        a = Store()
        a.put("k", tomb(2))
        a.merge_push_pull({"k": live(1)})
        a.put("k", live(1))
        return a.get("k")["is_tombstone"]
    cr.check("Store: ban cu (Ver 1) khong hoi sinh key da bi tombstone", 4, st2)

    def st3():
        a = Store()
        a.put("k", tomb(2))
        reply, upd = a.merge_push_pull({"k": live(1)})
        return reply.get("k", {}).get("is_tombstone") is True and upd == []
    cr.check("merge: tombstone duoc tra ve (pull) cho peer con gia tri cu", 3, st3)

    def st4():
        a = Store()
        a.put("k", live(1))
        a.merge_push_pull({"k": tomb(2)})
        return a.get("k")["is_tombstone"]
    cr.check("merge: tombstone nhan duoc (push) ghi de gia tri cu", 2, st4)

    B = Cluster(0.3)
    c = B.client()
    cv = B.client(verbose=True)
    c.write("user1", "Bob", nw=3, nr=3, prefer=[1, 2, 3])
    wait_for(lambda: all(B.ver(i, "user1") == 1 for i in range(1, 6)), 20)
    B.kill(5)  # S5 giu gia tri cu "Bob" Ver 1 nhung se mat state khi restart -> dung PUT thu cong
    B.start(5)
    B.wait_up(5)
    buf = io.StringIO()
    holder = {}

    def dele():
        with contextlib.redirect_stdout(buf):
            holder["v"] = cv.delete("user1", nw=3, nr=3, prefer=[1, 2, 3])
        return holder["v"] == 2
    cr.check("delete tra Ver 2 (= version cu + 1)", 3, dele)
    cr.check("trace \"[CLIENT] Delete key='user1' -> Written as Tombstone (Ver 2)\"", 2,
             lambda: "[CLIENT] Delete key='user1' -> Written as Tombstone (Ver 2)" in buf.getvalue())
    cr.check("read sau delete (quorum giao tai tombstone) -> NOT FOUND", 3,
             lambda: c.read("user1", nr=3, nw=3, prefer=[3, 4, 5]) is None)
    cr.check("tombstone luu is_tombstone=True, version 2 tren node ghi", 1,
             lambda: B.dump(1)["user1"]["is_tombstone"] is True and B.dump(1)["user1"]["version"] == 2)

    def conv():
        def ok():
            ds = [B.dump(i) for i in range(1, 6)]
            return all(d and d.get("user1", {}).get("is_tombstone") and d["user1"]["version"] == 2
                       for d in ds)
        return wait_for(ok, 20)
    cr.check("tombstone gossip -> ca 5 node hoi tu", 3, conv)

    def stale_node():
        # tiem lai gia tri cu Ver 1 vao S4 (gia lap node cu), gossip khong duoc hoi sinh key
        B.rpc(4, {"op": "GOSSIP", "state": {"user1": live(1)}})
        time.sleep(2.5)
        return all((B.dump(i) or {}).get("user1", {}).get("is_tombstone") for i in range(1, 6)) \
            and c.read("user1", nr=3, nw=3) is None
    cr.check("gui lai ban cu Ver 1 va doi nhieu vong gossip: key khong hoi sinh", 3, stale_node)

    def rewrite():
        v = c.write("user1", "Eve", nw=3, nr=3)
        return v == 3 and c.read("user1", nr=3, nw=3) == "Eve" and \
            wait_for(lambda: all(B.ver(i, "user1") == 3 for i in range(1, 6)), 20)
    cr.check("ghi lai sau delete duoc Ver 3 (> tombstone) va hoi tu", 1, rewrite)
    B.close()


def grade_docs():
    cr = Crit("Documentation", 10)
    try:
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            t = f.read().lower()
    except OSError:
        t = ""
    cr.check("README.md ton tai, du dai (>=800 ky tu)", 2, lambda: len(t) >= 800)
    cr.check("huong dan chay (python3 main.py, --demo/--test)", 2,
             lambda: "main.py" in t and "--demo" in t and "--test" in t)
    cr.check("mo ta Gifford quorum (NR, NW, NR+NW>N, NW>N/2)", 2,
             lambda: "gifford" in t and "nr+nw" in t.replace(" ", "") and "n/2" in t)
    cr.check("mo ta gossip push-pull anti-entropy", 2,
             lambda: "gossip" in t and "push" in t and "pull" in t and "anti-entropy" in t)
    cr.check("mo ta tombstone / death certificate, gioi han, cau truc file", 2,
             lambda: "tombstone" in t and ("giới hạn" in t or "limitation" in t) and "node.py" in t)


def main():
    t0 = time.time()
    for fn in (grade_gifford, grade_antientropy, grade_tombstone, grade_docs):
        try:
            fn()
        except Exception as e:  # noqa
            print(f"[FAIL] {fn.__name__} :: loi bo cham/khoi tao: {type(e).__name__}: {e}", flush=True)
            if not any(r.name.lower().startswith(fn.__name__[6:8]) for r in RESULTS):
                pass
        finally:
            cleanup()
    names = {"grade_gifford": ("Gifford quorum voting", 35), "grade_antientropy": ("Anti-entropy sync", 30),
             "grade_tombstone": ("Tombstone handling", 25), "grade_docs": ("Documentation", 10)}
    have = {r.name for r in RESULTS}
    for n, m in names.values():
        if n not in have:
            Crit(n, m)
    order = [v[0] for v in names.values()]
    RESULTS.sort(key=lambda r: order.index(r.name))
    total = 0
    crits = []
    print()
    for r in RESULTS:
        sc = min(r.score, r.max)
        total += sc
        print(f"== {r.name}: {sc}/{r.max}")
        crits.append({"name": r.name, "max": r.max, "score": sc, "checks": r.checks})
    with open(os.path.join(HERE, "grade_result.json"), "w", encoding="utf-8") as f:
        json.dump({"criteria": crits, "total": total}, f, ensure_ascii=False, indent=2)
    print(f"(thoi gian {time.time() - t0:.1f}s)")
    print(f"TOTAL SCORE: {total}/100")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except BaseException as e:  # noqa
        cleanup()
        print(f"grader loi: {e}", file=sys.stderr)
        rc = 2
    sys.exit(rc)
