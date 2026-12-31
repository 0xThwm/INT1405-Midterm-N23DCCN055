#!/usr/bin/env python3
"""Bộ chấm tự động Lab 04 (Bully leader election). Chỉ dùng stdlib, Python 3.10+.

Chạy: python3 grade.py   (từ mọi cwd). Khởi chạy 5 process thật (main.py --node k) qua socket
trên cổng trống chọn ngẫu nhiên, tiêm lỗi (kill / SIGSTOP leader), đọc log và chấm theo rubric.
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

import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
os.chdir(HERE)
PY = sys.executable
N = 5


# ------------------------------------------------------------------ hạ tầng
def free_base() -> int:
    for _ in range(200):
        base = random.randint(20000, 60000)
        socks = []
        try:
            for k in range(0, N + 2):
                s = socket.socket()
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("127.0.0.1", base + k))
                socks.append(s)
            return base
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise RuntimeError("không tìm được dải cổng trống")


def rpc(port: int, msg: dict, timeout: float = 0.5):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps(msg) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                c = s.recv(65536)
                if not c:
                    break
                buf += c
            return json.loads(buf.decode()) if buf else None
    except (OSError, ValueError):
        return None


class Cluster:
    def __init__(self):
        self.base = free_base()
        self.dir = tempfile.mkdtemp(prefix="lab04grade_")
        self.procs: dict[int, subprocess.Popen] = {}
        self.t0 = time.time()
        self.first_seen: dict[str, float] = {}

    def start(self):
        for k in range(1, N + 1):
            f = open(os.path.join(self.dir, f"p{k}.log"), "wb")
            self.procs[k] = subprocess.Popen(
                [PY, "-u", os.path.join(HERE, "main.py"), "--node", str(k), "--base-port", str(self.base)],
                stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=HERE,
                start_new_session=True)
            f.close()
        end = time.time() + 8
        while time.time() < end:
            if all(self.status(k) is not None for k in self.procs):
                return True
            time.sleep(0.1)
        return False

    def port(self, k):
        return self.base + k

    def status(self, k):
        r = rpc(self.port(k), {"op": "STATUS"})
        return r.get("leader") if r else None

    def log(self, k) -> str:
        try:
            with open(os.path.join(self.dir, f"p{k}.log"), "r", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def alllog(self) -> str:
        return "".join(self.log(k) for k in range(1, N + 1))

    def sig(self, k, s):
        p = self.procs.get(k)
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, s)
            except OSError:
                pass

    def kill(self, k):
        self.sig(k, signal.SIGKILL)
        try:
            self.procs[k].wait(timeout=3)
        except Exception:
            pass

    def wait_agree(self, alive, want, timeout):
        """Poll đến khi mọi node alive báo leader == want; ghi mốc thời gian 'Timeout detected' đầu tiên."""
        end = time.time() + timeout
        while time.time() < end:
            if "detect" not in self.first_seen and "Timeout detected!" in self.alllog():
                self.first_seen["detect"] = time.time()
            if all(self.status(k) == want for k in alive):
                if "detect" not in self.first_seen and "Timeout detected!" in self.alllog():
                    self.first_seen["detect"] = time.time()
                return True
            time.sleep(0.05)
        return False

    def stop(self):
        for k in list(self.procs):
            self.sig(k, signal.SIGCONT)
            self.sig(k, signal.SIGKILL)
        for p in self.procs.values():
            try:
                p.wait(timeout=3)
            except Exception:
                pass
        try:
            for f in os.listdir(self.dir):
                os.remove(os.path.join(self.dir, f))
            os.rmdir(self.dir)
        except OSError:
            pass


# ------------------------------------------------------------------ kịch bản
S: dict = {}   # kết quả các kịch bản


def scenario(name):
    def deco(fn):
        def run():
            c = Cluster()
            try:
                if not c.start():
                    S[name] = {"error": "cụm không khởi động được"}
                    return
                S[name] = fn(c)
            except Exception:
                S[name] = {"error": traceback.format_exc(limit=3)}
            finally:
                c.stop()
        return run
    return deco


@scenario("healthy")
def sc_healthy(c: Cluster):
    time.sleep(4.0)                                    # ~8 chu kỳ heartbeat mặc định
    quiet_log = c.alllog()
    leaders = {k: c.status(k) for k in range(1, N + 1)}
    # P1..P4 đều còn sống: kích hoạt bầu cử thủ công tại P2 -> P5 phải thắng, vẫn là leader
    rpc(c.port(2), {"op": "ELECTION", "from": 1})
    time.sleep(1.5)
    after = {k: c.status(k) for k in range(1, N + 1)}
    return {"quiet_log": quiet_log, "leaders": leaders, "after": after, "log": c.alllog()}


@scenario("kill5")
def sc_kill5(c: Cluster):
    time.sleep(1.0)
    t_kill = time.time()
    c.kill(5)
    agree = c.wait_agree([1, 2, 3, 4], 4, 15)
    t_agree = time.time()
    time.sleep(0.8)
    return {"agree": agree, "t_detect": c.first_seen.get("detect"), "t_kill": t_kill,
            "t_agree": t_agree, "log": c.alllog(), "logs": {k: c.log(k) for k in range(1, N + 1)},
            "final": {k: c.status(k) for k in (1, 2, 3, 4)}}


@scenario("kill54")
def sc_kill54(c: Cluster):
    time.sleep(1.0)
    c.kill(5)
    c.kill(4)
    agree = c.wait_agree([1, 2, 3], 3, 20)
    time.sleep(0.8)
    return {"agree": agree, "log": c.alllog(), "logs": {k: c.log(k) for k in range(1, N + 1)},
            "final": {k: c.status(k) for k in (1, 2, 3)}}


@scenario("hung5")
def sc_hung5(c: Cluster):
    time.sleep(1.0)
    c.sig(5, signal.SIGSTOP)                           # leader treo: còn nghe cổng nhưng không trả lời
    agree = c.wait_agree([1, 2, 3, 4], 4, 15)
    return {"agree": agree, "log": c.alllog()}


def sc_demo():
    base = free_base()
    try:
        r = subprocess.run([PY, os.path.join(HERE, "main.py"), "--demo", "--base-port", str(base)],
                           capture_output=True, text=True, timeout=45, cwd=HERE, stdin=subprocess.DEVNULL)
        S["demo"] = {"out": r.stdout + r.stderr, "rc": r.returncode}
    except Exception:
        S["demo"] = {"error": traceback.format_exc(limit=3)}


# ------------------------------------------------------------------ khung chấm
CRITERIA: list[dict] = []


class Crit:
    def __init__(self, name, mx):
        self.d = {"name": name, "max": mx, "score": 0, "checks": []}
        CRITERIA.append(self.d)

    def check(self, desc, pts, fn):
        try:
            res = fn()
            ok, note = (res if isinstance(res, tuple) else (bool(res), ""))
        except Exception as e:
            ok, note = False, f"exception: {type(e).__name__}: {e}"
        got = pts if ok else 0
        self.d["score"] += got
        self.d["checks"].append({"desc": desc, "pass": bool(ok), "points": got, "max": pts, "note": note})
        print(f"[{'PASS' if ok else 'FAIL'}] {self.d['name']} :: {desc} (+{got}/{pts})"
              + (f"  [{note}]" if note and not ok else ""), flush=True)

    def done(self):
        print(f"--- {self.d['name']}: {self.d['score']}/{self.d['max']}", flush=True)


def g(name, key=None):
    d = S.get(name) or {}
    if "error" in d:
        raise RuntimeError(f"kịch bản {name} lỗi: {d['error'].strip().splitlines()[-1]}")
    return d if key is None else d[key]


def lines_of(text):
    return text.splitlines()


def main():
    t_start = time.time()
    for fn in (sc_healthy, sc_kill5, sc_kill54, sc_hung5, sc_demo):
        try:
            fn()
        except Exception:
            S[fn.__name__] = {"error": traceback.format_exc(limit=3)}
    alllogs = lambda: "".join(g(n, "log") for n in ("healthy", "kill5", "kill54", "hung5"))

    # ---------------- 1. Election protocol logic (40)
    c1 = Crit("Election protocol logic", 40)
    c1.check("kill P5 -> P1..P4 đều đồng ý leader P4", 10,
             lambda: (g("kill5", "agree") and set(g("kill5", "final").values()) == {4}, str(S.get("kill5", {}).get("final"))))

    def unique_leader():
        lg = g("kill5", "logs")
        who = [k for k, t in lg.items() if "NEW LEADER" in t]
        return who == [4], f"NEW LEADER bởi {who}"
    c1.check("chỉ P4 tuyên bố NEW LEADER (không có leader giả)", 2, unique_leader)
    c1.check("kill P5+P4 -> P1..P3 đồng ý leader P3", 8,
             lambda: (g("kill54", "agree") and set(g("kill54", "final").values()) == {3}, str(S.get("kill54", {}).get("final"))))

    def only_higher():
        bad, seen = [], 0
        for m in re.finditer(r"^\[P(\d)\] Send ELECTION -> (.+)$", alllogs(), re.M):
            seen += 1
            k = int(m.group(1))
            tg = [int(x) for x in re.findall(r"P(\d)", m.group(2))]
            if tg != list(range(k + 1, N + 1)):
                bad.append(m.group(0))
        return seen > 0 and not bad, f"seen={seen} bad={bad[:2]}"
    c1.check("ELECTION chỉ gửi tới ĐÚNG mọi id cao hơn", 4, only_higher)

    def bcast_lower():
        bad, seen = [], 0
        for m in re.finditer(r"^\[P(\d)\] Broadcast COORDINATOR victory to (.+)$", alllogs(), re.M):
            seen += 1
            k = int(m.group(1))
            if [int(x) for x in re.findall(r"P(\d)", m.group(2))] != list(range(1, k)):
                bad.append(m.group(0))
        return seen > 0 and not bad, f"seen={seen} bad={bad[:2]}"
    c1.check("COORDINATOR phát tới đúng mọi id thấp hơn", 4, bcast_lower)

    def ignore_lower():
        from node import BullyNode
        n = BullyNode(3, base_port=free_base(), quiet=True)
        n.handle({"op": "COORDINATOR", "leader": 2})
        a = n.leader
        n.handle({"op": "COORDINATOR", "leader": 4})
        return a == 5 and n.leader == 4, f"{a},{n.leader}"
    c1.check("bỏ qua COORDINATOR từ id thấp hơn, nhận từ id cao hơn", 3, ignore_lower)

    def all_alive():
        d = g("healthy")
        ok = set(d["after"].values()) == {5} and re.search(r"^\[P2\] Send ELECTION -> P3, P4, P5", d["log"], re.M)
        return bool(ok), str(d["after"])
    c1.check("mọi node sống, P2 khởi động bầu cử -> P5 vẫn thắng", 3, all_alive)

    def reply_ok():
        from node import BullyNode
        n = BullyNode(4, base_port=free_base(), quiet=True, rpc_timeout=0.1, coord_wait=0.2)
        r = n.handle({"op": "ELECTION", "from": 2})
        n.stop_evt.set()
        return r.get("answer") == "OK", str(r)
    c1.check("node cao hơn trả lời OK cho ELECTION", 3, reply_ok)

    def takeover():
        txt = alllogs()
        recv = re.findall(r"^\[P(\d)\] Recv ELECTION -> Reply OK", txt, re.M)
        if not recv:
            return False, "không có Recv ELECTION"
        for k in set(recv):
            mine = [l for l in lines_of(txt) if l.startswith(f"[P{k}] ")]
            if not any(("Send ELECTION" in l or "NEW LEADER" in l or "Recv COORDINATOR" in l or "đã là leader" in l)
                       for l in mine):
                return False, f"P{k} nhận ELECTION nhưng không tiếp quản"
        return True, ""
    c1.check("node nhận ELECTION tiếp quản (bầu cử tiếp / tuyên bố)", 3, takeover)
    c1.done()

    # ---------------- 2. Automated failure detection (30)
    c2 = Crit("Automated failure detection", 30)

    def no_false():
        d = g("healthy")
        q = d["quiet_log"]
        bad = [l for l in lines_of(q) if "Timeout detected" in l or "ELECTION" in l]
        return not bad and set(d["leaders"].values()) == {5}, f"{bad[:2]} {d['leaders']}"
    c2.check("leader khỏe 4s: không có timeout/bầu cử sai", 8, no_false)
    c2.check("sau khi kill P5: có log 'Timeout detected!' tự động", 5,
             lambda: bool(re.search(r"^\[P[1-4]\] Timeout detected! Initiating Election\.\.\.", g("kill5", "log"), re.M)))

    def det_time():
        d = g("kill5")
        if d["t_detect"] is None:
            return False, "không phát hiện"
        dt = d["t_detect"] - d["t_kill"]
        return dt <= 3.0, f"{dt:.2f}s"
    c2.check("thời gian phát hiện <= 3s sau khi kill", 5, det_time)

    def conv_time():
        d = g("kill5")
        dt = d["t_agree"] - d["t_kill"]
        return d["agree"] and dt <= 8.0, f"{dt:.2f}s"
    c2.check("hội tụ leader mới <= 8s, không can thiệp tay", 4, conv_time)

    def hung():
        d = g("hung5")
        return d["agree"] and "Timeout detected!" in d["log"], "leader treo (SIGSTOP) -> P4"
    c2.check("phát hiện leader TREO (không trả lời) -> P4", 8, hung)
    c2.done()

    # ---------------- 3. Execution trace output (20)
    c3 = Crit("Execution trace output", 20)

    def demo_out():
        return g("demo", "out")
    def rx(pat, flags=re.M):
        return lambda: (bool(re.search(pat, demo_out(), flags)), "")
    c3.check("[SYSTEM] Active Leader P5 terminated.", 3, rx(r"^\[SYSTEM\] Active Leader P5 terminated\.$"))
    c3.check("[Pk] Timeout detected! Initiating Election...", 4,
             rx(r"^\[P\d\] Timeout detected! Initiating Election\.\.\.$"))
    c3.check("[Pk] Send ELECTION -> P.., P..", 3, rx(r"^\[P\d\] Send ELECTION -> P\d(, P\d)*$"))

    def recv_ok():
        txt = demo_out() + alllogs()
        return bool(re.search(r"^\[P\d\] Recv ELECTION -> Reply OK", txt, re.M)), ""
    c3.check("[Pk] Recv ELECTION -> Reply OK", 3, recv_ok)
    c3.check("[P4] Timeout waiting for P5 -> NEW LEADER!", 3,
             rx(r"^\[P4\] Timeout waiting for P5 -> NEW LEADER!$"))
    c3.check("[P4] Broadcast COORDINATOR victory to P1, P2, P3", 3,
             rx(r"^\[P4\] Broadcast COORDINATOR victory to P1, P2, P3$"))

    def order():
        o = demo_out()
        idx = [re.search(p, o, re.M) for p in (r"Active Leader P5 terminated", r"Timeout detected!",
                                               r"NEW LEADER!", r"Broadcast COORDINATOR")]
        if not all(idx):
            return False, "thiếu dòng"
        pos = [m.start() for m in idx]
        return pos == sorted(pos) and g("demo", "rc") == 0, f"rc={S['demo'].get('rc')}"
    c3.check("thứ tự sự kiện đúng và demo exit 0", 1, order)
    c3.done()

    # ---------------- 4. Design report (10)
    c4 = Crit("Design report", 10)

    def readme():
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            return f.read()

    def kw(pats, mn=1):
        def f():
            t = readme().lower()
            hit = [p for p in pats if re.search(p, t)]
            return len(hit) >= mn, f"hit={hit}"
        return f
    c4.check("nêu thuật toán chọn (Bully/Ring)", 1, kw([r"bully", r"ring"]))
    c4.check("mô tả thông điệp ELECTION/OK/COORDINATOR", 2, kw([r"election", r"\bok\b", r"coordinator"], 3))
    c4.check("cơ chế phát hiện lỗi: heartbeat/ping/timeout", 2, kw([r"heartbeat|ping", r"timeout"], 2))
    c4.check("phân tích độ phức tạp thông điệp", 1, kw([r"o\(n", r"độ phức tạp|complexity"], 1))
    c4.check("kịch bản lỗi / fault injection", 1, kw([r"kịch bản lỗi|fault|kill|crash|chết"], 1))
    c4.check("kiến trúc: socket/process/thread", 1, kw([r"socket|tcp", r"process|thread"], 2))
    c4.check("giới hạn / trade-off (split-brain, so sánh Ring)", 1, kw([r"giới hạn|limitation", r"split-brain|ring|đánh đổi|trade-off"], 2))
    c4.check("README đủ dài (>= 1500 ký tự)", 1, lambda: (len(readme()) >= 1500, str(len(readme()))))
    c4.done()

    total = sum(c["score"] for c in CRITERIA)
    out = {"criteria": [{"name": c["name"], "max": c["max"], "score": c["score"], "checks": c["checks"]}
                        for c in CRITERIA], "total": total}
    try:
        with open(os.path.join(HERE, "grade_result.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    except OSError:
        pass
    print(f"(thời gian chấm: {time.time() - t_start:.1f}s)")
    print(f"TOTAL SCORE: {total}/100")
    return 0


if __name__ == "__main__":
    sys.exit(main())
