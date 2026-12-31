#!/usr/bin/env python3
"""Bo cham tu dong Lab 05 - Two-Phase Commit (stdlib only).

Chay:  python3 grade.py          (hoac ./run_grader.sh)
Rubric (Lecture 05, slide 54): 2PC protocol & state machines 40 | Stable storage WAL 30 |
Failure injection & log recovery 20 | Design report & documentation 10.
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
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA: list = []
_cleanup: list = []


# ------------------------------------------------------------------ khung cham diem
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


def free_base(n: int = 4) -> int:
    for _ in range(300):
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


def wait_for(pred, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return bool(pred())


class Env:
    """1 Coordinator + 3 Participant chay bang thread, WAL trong thu muc tam, cong rieng."""

    def __init__(self, quiet=True):
        import transport
        from coordinator import Coordinator
        from participant import Participant
        self.transport, self.Coordinator, self.Participant = transport, Coordinator, Participant
        self.dir = tempfile.mkdtemp(prefix="lab05g_")
        self.base = free_base()
        self.quiet = quiet
        self.parts, self.coord = {}, None
        _cleanup.append(self)

    def wal(self, name):
        return os.path.join(self.dir, name)

    def new_coord(self):
        self.coord = self.Coordinator(self.wal("c.wal"), port=self.base, base=self.base,
                                      vote_timeout=0.5, quiet=self.quiet).start()
        return self.coord

    def new_part(self, i, hook=None):
        self.parts[i] = self.Participant(i, self.wal(f"p{i}.wal"), self.base, self.base,
                                         quiet=self.quiet, crash_hook=hook).start()
        return self.parts[i]

    def boot(self, hooks=None):
        self.new_coord()
        for i in (1, 2, 3):
            self.new_part(i, (hooks or {}).get(i))
        return self

    def rpc(self, who, msg, timeout=2.0):
        return self.transport.rpc(self.base + who, msg, timeout)

    def wal_recs(self, name):
        from wal import WriteAheadLog
        return [r["rec"] for r in WriteAheadLog(self.wal(name)).read_all()]

    def close(self):
        for p in self.parts.values():
            with contextlib.suppress(Exception):
                p.stop()
        if self.coord:
            with contextlib.suppress(Exception):
                self.coord.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


def env(quiet=True):
    return Env(quiet)


W3 = lambda k="k": {1: (k, 1), 2: (k, 2), 3: (k, 3)}  # noqa: E731


def capture_trace(fn):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn()
    return buf.getvalue()


# ------------------------------------------------------------------ A. 2PC protocol & state machines (40)
def grade_protocol():
    c = Crit("2PC protocol & state machines", 40)

    def all_commit():
        e = env().boot()
        out = e.coord.execute(1, W3())
        return (out == "COMMIT" and [e.parts[i].store for i in (1, 2, 3)] == [{"k": 1}, {"k": 2}, {"k": 3}]
                and all(not e.parts[i].locks for i in (1, 2, 3))
                and e.wal_recs("c.wal") == ["START_2PC", "GLOBAL_COMMIT"])
    c.check("tat ca VOTE_COMMIT -> GLOBAL_COMMIT, ap dung gia tri, nha khoa, WAL coordinator dung thu tu", 5, all_commit)

    def one_abort():
        e = env().boot()
        e.parts[3].locks["k"] = "ADMIN"
        out = e.coord.execute(2, W3())
        return (out == "ABORT" and all(e.parts[i].store == {} for i in (1, 2, 3))
                and e.parts[1].locks == {} and e.parts[2].locks == {}
                and e.wal_recs("c.wal") == ["START_2PC", "GLOBAL_ABORT"]
                and e.wal_recs("p3.wal")[0] == "VOTE_ABORT" and e.wal_recs("p1.wal") == ["VOTE_COMMIT", "GLOBAL_ABORT"])
    c.check("1 VOTE_ABORT (xung dot khoa) -> GLOBAL_ABORT, rollback moi participant, nha khoa", 7, one_abort)

    def timeout_abort():
        e = env().boot()
        e.parts[2].stop()
        out = e.coord.execute(3, W3())
        return out == "ABORT" and e.parts[1].store == {} and e.wal_recs("c.wal")[-1] == "GLOBAL_ABORT"
    c.check("participant khong phan hoi (timeout) bi coi la VOTE_ABORT", 4, timeout_abort)

    def state_machine():
        e = env().boot()
        p = e.parts[1]
        init_ok = p.tx.get(5) is None
        e.rpc(1, {"op": "VOTE_REQUEST", "tx": 5, "key": "a", "value": 1})
        ready = p.tx[5]["state"] == "READY" and p.locks.get("a") == 5
        e.rpc(1, {"op": "GLOBAL_COMMIT", "tx": 5})
        done = p.tx[5]["state"] == "COMMIT" and p.store == {"a": 1} and "a" not in p.locks
        e.rpc(1, {"op": "VOTE_REQUEST", "tx": 6, "key": "b", "value": 1})
        e.rpc(1, {"op": "GLOBAL_ABORT", "tx": 6})
        ab = p.tx[6]["state"] == "ABORT" and "b" not in p.store and "b" not in p.locks
        return init_ok and ready and done and ab
    c.check("may trang thai participant INIT -> READY -> COMMIT / ABORT dung (khoa + gia tri)", 4, state_machine)

    def lock_blocks():
        e = env().boot()
        r1 = e.rpc(1, {"op": "VOTE_REQUEST", "tx": 7, "key": "x", "value": 1})
        r2 = e.rpc(1, {"op": "VOTE_REQUEST", "tx": 8, "key": "x", "value": 2})
        r3 = e.rpc(1, {"op": "VOTE_REQUEST", "tx": 8, "key": "y", "value": 2})
        return r1["vote"] == "VOTE_COMMIT" and r2["vote"] == "VOTE_ABORT" and r3["vote"] == "VOTE_ABORT"
    c.check("khoa dang bi giu boi tx khac -> VOTE_ABORT (va phieu lap lai nhat quan)", 3, lock_blocks)

    def idempotent():
        e = env().boot()
        e.coord.execute(4, W3())
        a = [e.rpc(1, {"op": "GLOBAL_COMMIT", "tx": 4}) for _ in range(2)]
        again = e.coord.execute(4, W3())
        v = e.rpc(1, {"op": "VOTE_REQUEST", "tx": 4, "key": "k", "value": 1})
        return (all(x and x.get("ack") for x in a) and again == "COMMIT"
                and e.parts[1].store == {"k": 1} and v["vote"] == "VOTE_COMMIT"
                and e.wal_recs("c.wal").count("START_2PC") == 1)
    c.check("xu ly lap lai an toan (GLOBAL_*, BEGIN, VOTE_REQUEST) - khong ghi/ap dung hai lan", 4, idempotent)

    def decision_api():
        e = env().boot()
        e.coord.running.add(6)
        u = e.rpc(0, {"op": "DECISION", "tx": 6})["decision"]
        e.coord.execute(1, W3())
        k = e.rpc(0, {"op": "DECISION", "tx": 1})["decision"]
        p = e.rpc(0, {"op": "DECISION", "tx": 99})["decision"]
        return (u, k, p) == ("UNKNOWN", "COMMIT", "ABORT")
    c.check("Coordinator tra DECISION: UNKNOWN khi dang chay, quyet dinh da ghi, presumed abort cho tx la", 3, decision_api)

    def sequence():
        e = env().boot()
        e.parts[3].locks["k"] = "ADMIN"
        a = e.coord.execute(1, W3())
        e.parts[3].locks.pop("k")
        b = e.coord.execute(2, W3())
        return a == "ABORT" and b == "COMMIT" and e.parts[3].store == {"k": 3}
    c.check("nhieu giao dich lien tiep: abort roi commit tren cung khoa (khoa da nha sach)", 3, sequence)

    def trace_commit():
        e = env(quiet=False).boot()
        e.parts[3].locks["k"] = "ADMIN"
        return capture_trace(lambda: e.coord.execute(101, W3()))
    t = {}

    def trace_ok():
        t["abort"] = trace_commit()
        s = t["abort"]
        # Cac participant tra loi song song nen thu tu P1/P2/P3 khong co dinh: kiem thu tu theo GIAI DOAN.
        def at(p, start=0):
            m = re.search(p, s[start:])
            return start + m.start() if m else -1
        a = at(r"\[COORD\] Tx 101 Started -> Log START_2PC")
        b = at(r"\[COORD\] Multicast VOTE_REQUEST", a)
        votes = [at(r"\[P1\] Log VOTE_COMMIT -> Reply VOTE_COMMIT", b), at(r"\[P2\] Log VOTE_COMMIT -> Reply VOTE_COMMIT", b),
                 at(r"\[P3\] Lock Conflict! -> Log VOTE_ABORT -> Reply VOTE_ABORT", b)]
        d = at(r"\[COORD\] Recv VOTE_ABORT -> Log GLOBAL_ABORT", b)
        e = at(r"\[COORD\] Multicast GLOBAL_ABORT", d)
        acks = [at(rf"\[P{i}\] Recv GLOBAL_ABORT -> Rollback -> Reply ACK", e) for i in (1, 2)]
        return min(a, b, d, e, *votes, *acks) >= 0 and max(votes) < d < e
    c.check("trace console khop mau slide (dung dinh dang va thu tu cac dong)", 7, trace_ok)


# ------------------------------------------------------------------ B. Stable storage WAL (30)
def grade_wal():
    c = Crit("Stable storage WAL", 30)
    from wal import WriteAheadLog

    def fsync_each():
        import wal as walmod
        calls = []
        real = os.fsync
        walmod.os.fsync = lambda fd: (calls.append(fd), real(fd))[1]
        try:
            d = tempfile.mkdtemp(prefix="lab05w_")
            _cleanup.append(type("D", (), {"close": staticmethod(lambda: shutil.rmtree(d, ignore_errors=True))}))
            w = WriteAheadLog(os.path.join(d, "x.wal"))
            for i in range(3):
                w.append({"rec": "A", "tx": i})
            return len(calls) >= 3
        finally:
            walmod.os.fsync = real
    c.check("append goi fsync cho tung ban ghi (ghi dong bo xuong dia)", 6, fsync_each)

    def roundtrip():
        d = tempfile.mkdtemp(prefix="lab05w_")
        p = os.path.join(d, "x.wal")
        w = WriteAheadLog(p)
        w.append({"rec": "A", "tx": 1})
        w.append({"rec": "B", "tx": 1})
        with open(p, "a") as f:
            f.write('{"rec": "C", "tx"')
        got = [r["rec"] for r in WriteAheadLog(p).read_all()]
        shutil.rmtree(d, ignore_errors=True)
        return got == ["A", "B"] and WriteAheadLog(os.path.join(d, "none.wal")).read_all() == []
    c.check("doc lai log dung, bo dong cuoi bi cat do, file chua co -> rong", 5, roundtrip)

    def json_lines():
        e = env().boot()
        e.coord.execute(1, W3())
        for name in ("c.wal", "p1.wal"):
            with open(e.wal(name)) as f:
                for ln in f:
                    r = json.loads(ln)
                    if "rec" not in r or "tx" not in r:
                        return False
        return True
    c.check("moi ban ghi la 1 dong JSON co 'rec' va 'tx'", 2, json_lines)

    def coord_start_before_send():
        import coordinator as cm
        e = env()
        seen = {}
        real = cm.transport.rpc

        def spy(port, msg, timeout=1.0):
            if msg.get("op") == "VOTE_REQUEST":
                seen.setdefault("vote", e.wal_recs("c.wal"))
            if msg.get("op") in ("GLOBAL_COMMIT", "GLOBAL_ABORT"):
                seen.setdefault("glob", e.wal_recs("c.wal"))
            return real(port, msg, timeout)
        e.boot()
        cm.transport.rpc = spy
        try:
            e.coord.execute(1, W3())
        finally:
            cm.transport.rpc = real
        c.extra = seen
        return seen.get("vote") == ["START_2PC"]
    c.check("Coordinator ghi START_2PC xuong WAL TRUOC khi gui VOTE_REQUEST", 5, coord_start_before_send)
    c.check("Coordinator ghi GLOBAL_* xuong WAL TRUOC khi multicast quyet dinh",
            5, lambda: getattr(c, "extra", {}).get("glob") == ["START_2PC", "GLOBAL_COMMIT"])

    def part_vote_before_reply():
        e = env().boot()
        p = e.parts[1]
        events = []
        real = p.wal.append
        p.wal.append = lambda r: (events.append("wal:" + r["rec"]), real(r))[1]
        resp = p.handle({"op": "VOTE_REQUEST", "tx": 11, "key": "q", "value": 1})
        events.append("reply:" + resp["vote"] if isinstance(resp, dict) else "reply")
        p.parts = None
        e.parts[3].locks["z"] = "ADMIN"
        p3 = e.parts[3]
        ev3 = []
        r3 = p3.wal.append
        p3.wal.append = lambda r: (ev3.append("wal:" + r["rec"]), r3(r))[1]
        resp3 = p3.handle({"op": "VOTE_REQUEST", "tx": 12, "key": "z", "value": 1})
        ev3.append("reply")
        return (events == ["wal:VOTE_COMMIT", "reply:VOTE_COMMIT"] and ev3 == ["wal:VOTE_ABORT", "reply"]
                and resp3["vote"] == "VOTE_ABORT")
    c.check("Participant ghi VOTE_COMMIT / VOTE_ABORT xuong WAL TRUOC khi tra loi", 5, part_vote_before_reply)

    def part_logs_decision():
        e = env().boot()
        e.coord.execute(1, W3())
        e.parts[3].locks["j"] = "ADMIN"
        e.coord.execute(2, W3("j"))
        return e.wal_recs("p1.wal") == ["VOTE_COMMIT", "GLOBAL_COMMIT", "VOTE_COMMIT", "GLOBAL_ABORT"]
    c.check("Participant ghi quyet dinh GLOBAL_COMMIT/GLOBAL_ABORT vao WAL", 2, part_logs_decision)


# ------------------------------------------------------------------ C. Failure injection & recovery (20)
def grade_recovery():
    c = Crit("Failure injection & log recovery", 20)

    def crash_ready_recover():
        e = env()
        flag = {}

        def hook():
            e.parts[2].down = True
            flag["done"] = True
        e.boot({2: hook})
        e.parts[2].crash_after_vote = True
        out = e.coord.execute(7, W3("z"))
        wait_for(lambda: flag.get("done"))
        crashed_state = e.parts[2].tx[7]["state"] == "READY" and e.parts[2].store == {}
        e.parts[2].stop()
        reborn = e.new_part(2)                       # reboot tu WAL
        ok = wait_for(lambda: reborn.store == {"z": 2}, 8)
        return out == "COMMIT" and crashed_state and ok and reborn.locks == {} \
            and e.wal_recs("p2.wal") == ["VOTE_COMMIT", "GLOBAL_COMMIT"]
    c.check("P2 crash o READY -> reboot, replay WAL, hoi Coordinator, COMMIT + nha khoa", 5, crash_ready_recover)

    def in_doubt_keeps_lock():
        e = env().boot()
        e.rpc(2, {"op": "VOTE_REQUEST", "tx": 20, "key": "d", "value": 5})
        e.parts[2].stop()
        e.coord.stop()                                # coordinator khong lien lac duoc
        reborn = e.new_part(2)
        time.sleep(0.5)
        held = reborn.tx[20]["state"] == "READY" and reborn.locks.get("d") == 20 and reborn.store == {}
        r = e.rpc(2, {"op": "VOTE_REQUEST", "tx": 21, "key": "d", "value": 6})
        return held and r["vote"] == "VOTE_ABORT"
    c.check("in-doubt (READY, coordinator vang mat): giu khoa + cho, khong tu y quyet dinh", 4, in_doubt_keeps_lock)

    def init_crash():
        e = env()
        p = e.Participant(1, e.wal("new.wal"), e.base, e.base, quiet=True)
        p.recover()
        return p.store == {} and p.tx == {} and p.locks == {}
    c.check("crash o INIT (log rong) -> ABORT cuc bo, khong co trang thai/khoa du", 1, init_crash)

    def redo_commit():
        e = env().boot()
        e.coord.execute(30, W3("r"))
        e.parts[1].stop()
        reborn = e.new_part(1)
        return reborn.store == {"r": 1} and reborn.tx[30]["state"] == "COMMIT" and reborn.locks == {}
    c.check("reboot: redo gia tri cua giao dich da COMMIT tu WAL", 2, redo_commit)

    def coord_wait():
        e = env().boot()
        from wal import WriteAheadLog
        WriteAheadLog(e.wal("c.wal")).append({"rec": "START_2PC", "tx": 8})
        e.rpc(1, {"op": "VOTE_REQUEST", "tx": 8, "key": "k", "value": 1})
        e.coord.stop()
        e.new_coord()
        return (wait_for(lambda: e.parts[1].tx[8]["state"] == "ABORT") and e.coord.decisions.get(8) == "ABORT"
                and e.wal_recs("c.wal")[-1] == "GLOBAL_ABORT" and e.parts[1].locks == {})
    c.check("Coordinator crash o WAIT (co START_2PC, chua quyet dinh) -> ghi GLOBAL_ABORT + multicast", 3, coord_wait)

    def coord_commit():
        e = env().boot()
        from wal import WriteAheadLog
        e.rpc(1, {"op": "VOTE_REQUEST", "tx": 5, "key": "k", "value": 1})
        w = WriteAheadLog(e.wal("c.wal"))
        w.append({"rec": "START_2PC", "tx": 5})
        w.append({"rec": "GLOBAL_COMMIT", "tx": 5})
        e.coord.stop()
        e.new_coord()
        return wait_for(lambda: e.parts[1].store == {"k": 1})
    c.check("Coordinator crash o COMMIT (co GLOBAL_COMMIT) -> gui lai quyet dinh", 2, coord_commit)

    def demo_run():
        base = free_base()
        p = subprocess.run([sys.executable, os.path.join(HERE, "main.py"), "--demo", "--base-port", str(base)],
                           cwd=HERE, capture_output=True, text=True, timeout=60)
        o = p.stdout
        return (p.returncode == 0 and "Tx 101 Aborted Cleanly" in o and "Tx 102 Committed" in o
                and re.search(r"Recovery: .*READY.*hỏi Coordinator", o) and "đạt" in o)
    c.check("main.py --demo (4 process that): abort sach, commit, crash + reboot + recovery deu dat", 3, demo_run)


# ------------------------------------------------------------------ D. Design report (10)
def grade_docs():
    c = Crit("Design report & documentation", 10)
    try:
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            t = f.read().lower()
    except OSError:
        t = ""
    c.check("README.md ton tai, du dai (>=1000 ky tu), co huong dan chay (main.py --demo/--test)", 2,
            lambda: len(t) >= 1000 and "main.py" in t and "--demo" in t and "--test" in t)
    c.check("mo ta quy tac WAL (ghi truoc khi gui) va fsync", 2,
            lambda: "wal" in t and "fsync" in t and ("trước" in t or "before" in t))
    c.check("mo ta 2 phase: VOTE_REQUEST / VOTE_COMMIT / GLOBAL_COMMIT / GLOBAL_ABORT va timeout", 2,
            lambda: all(k in t for k in ("vote_request", "global_commit", "global_abort", "timeout")))
    c.check("mo ta phuc hoi: cay quyet dinh, in-doubt/READY, presumed abort", 2,
            lambda: ("recover" in t or "phục hồi" in t) and "ready" in t and "presumed abort" in t)
    c.check("neu gioi han (blocking) va cau truc file", 2,
            lambda: ("giới hạn" in t or "limitation" in t) and "blocking" in t and "participant.py" in t)


# ------------------------------------------------------------------ main
def main() -> int:
    t0 = time.time()
    for fn, nm, mx in ((grade_protocol, "2PC protocol & state machines", 40), (grade_wal, "Stable storage WAL", 30),
                       (grade_recovery, "Failure injection & log recovery", 20), (grade_docs, "Design report & documentation", 10)):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {nm} :: bo cham gap loi: {type(e).__name__}: {e}", flush=True)
            if not any(x.name == nm for x in CRITERIA):
                Crit(nm, mx)
        finally:
            for e in _cleanup:
                with contextlib.suppress(Exception):
                    e.close()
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
