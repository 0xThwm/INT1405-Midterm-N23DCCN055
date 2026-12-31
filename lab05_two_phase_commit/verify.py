#!/usr/bin/env python3
"""Lab 05 - kiểm chứng theo rubric MIDTERM (thang 10).

Chạy: python3 verify.py   (Windows: py verify.py). Python 3.10+, không cần cài thêm gói.
Exit code 0 khi đạt 10/10. Kết quả máy đọc được: verify_result.json.
"""
# ============================== KHUNG CHẤM (chỉ dùng stdlib) ==============================
import contextlib, io, json, os, random, re, socket, subprocess, sys, tempfile, threading, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
os.environ.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
for _s in (sys.stdout, sys.stderr):
    with contextlib.suppress(Exception):
        _s.reconfigure(encoding="utf-8", errors="replace")
RESULTS = []                      # (tiêu chí, mô tả, điểm, đạt?, lỗi)


def check(criterion, desc, points, fn):
    """Chạy 1 kiểm tra; im lặng log của bài, chỉ in PASS/FAIL."""
    err = ""
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            ok = bool(fn())
    except Exception as exc:                                  # noqa: BLE001
        ok, err = False, f"{type(exc).__name__}: {exc}"
    RESULTS.append((criterion, desc, points, ok, err))
    print(f"[{'PASS' if ok else 'FAIL'}] ({points if ok else 0}/{points}) {desc}" + (f"  <- {err}" if err else ""), flush=True)


def free_port(n=10):
    """Cổng đầu của một dải n cổng đang trống."""
    for _ in range(300):
        base = random.randint(20000, 60000)
        socks = []
        try:
            for k in range(n):
                s = socket.socket()
                socks.append(s)
                s.bind(("127.0.0.1", base + k))
            return base
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise RuntimeError("không tìm được cổng trống")


def run_main(args, log_name, timeout=120):
    """Chạy main.py ở process riêng, lưu console vào logs/<log_name>. Trả (exit code, output)."""
    p = subprocess.run([sys.executable, "main.py", *args], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    out = p.stdout + p.stderr
    os.makedirs("logs", exist_ok=True)
    with open(os.path.join("logs", log_name), "w", encoding="utf-8") as f:
        f.write(out)
    return p.returncode, out


def wait_for(pred, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return bool(pred())


def read(path):
    with open(os.path.join(HERE, path), encoding="utf-8", errors="replace") as f:
        return f.read()


def report_has(path, min_words, *groups):
    """Báo cáo tồn tại, đủ dài và mỗi nhóm chủ đề có ít nhất 1 từ khóa. Chất lượng nội dung: người chấm đọc."""
    t = read(path).lower()
    return len(t.split()) >= min_words and all(any(k.lower() in t for k in g) for g in groups)


def finish(title, weights):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")
    total, table = 0.0, []
    for name, pct in weights:
        rows = [r for r in RESULTS if r[0] == name]
        got = round(sum(r[2] for r in rows if r[3]), 2)
        mx = round(pct / 10, 2)
        assert abs(sum(r[2] for r in rows) - mx) < 1e-6, f"lệch trọng số ở {name}"
        total += got
        table.append({"criterion": name, "weight_percent": pct, "max": mx, "score": got,
                      "checks": [{"desc": d, "points": p, "passed": ok, "error": e} for _, d, p, ok, e in rows]})
        print(f"{name:<52} {pct:>3}%  {got:>5} / {mx}")
    total = round(total, 2)
    print(f"{'TỔNG ĐIỂM':<52} 100%  {total:>5} / 10")
    with open("verify_result.json", "w", encoding="utf-8") as f:
        json.dump({"lab": title, "total": total, "max": 10, "criteria": table}, f, ensure_ascii=False, indent=2)
    print("Chi tiết: verify_result.json | Trace của lần chấm: logs/verify_*.log | Chấm tay: RUBRIC.md")
    sys.stdout.flush()
    os._exit(0 if total >= 10 else 1)          # thoát hẳn, không chờ thread server nền
import coordinator as cm
from coordinator import Coordinator
from participant import Participant
from wal import WriteAheadLog

A, B, C, D = ("2PC Protocol & State Machines", "Stable Storage Write-Ahead Logging",
              "Failure Injection & Log Recovery Test", "Design Report & Documentation")


class Env:
    def __init__(self, crash=None):
        self.dir, self.base, self.parts = tempfile.mkdtemp(), free_port(5), {}
        self.coord = self.new_coord()
        for i in (1, 2, 3):
            self.parts[i] = self.new_part(i, (crash or {}).get(i))

    def wal(self, n):
        return os.path.join(self.dir, n)

    def recs(self, n):
        return [r["rec"] for r in WriteAheadLog(self.wal(n)).read_all()]

    def new_coord(self):
        return Coordinator(self.wal("coord.wal"), port=self.base, base=self.base, vote_timeout=0.5, quiet=True).start()

    def new_part(self, i, hook=None):
        return Participant(i, self.wal(f"p{i}.wal"), self.base, self.base, quiet=True, crash_hook=hook).start()


W = lambda k: {i: (k, i) for i in (1, 2, 3)}      # noqa: E731


def commit_path():
    e = Env()
    return (e.coord.execute(1, W("a")) == "COMMIT" and [e.parts[i].store for i in (1, 2, 3)] == [{"a": 1}, {"a": 2}, {"a": 3}]
            and e.recs("coord.wal") == ["START_2PC", "GLOBAL_COMMIT"])


def abort_path():
    e = Env(); e.parts[3].locks["a"] = "ADMIN"
    return (e.coord.execute(2, W("a")) == "ABORT" and all(e.parts[i].store == {} for i in (1, 2, 3))
            and not e.parts[1].locks and e.recs("p3.wal")[0] == "VOTE_ABORT" and e.recs("p1.wal") == ["VOTE_COMMIT", "GLOBAL_ABORT"])


def timeout_path():
    e = Env(); e.parts[2].stop()
    return e.coord.execute(3, W("a")) == "ABORT" and e.parts[1].store == {}


def wal_before_send():
    e, seen, real = Env(), {}, cm.transport.rpc

    def spy(port, msg, timeout=1.0):
        seen.setdefault(msg["op"], e.recs("coord.wal"))
        return real(port, msg, timeout)
    cm.transport.rpc = spy
    try:
        e.coord.execute(1, W("a"))
    finally:
        cm.transport.rpc = real
    return seen["VOTE_REQUEST"] == ["START_2PC"] and seen["GLOBAL_COMMIT"] == ["START_2PC", "GLOBAL_COMMIT"]


def part_wal_before_reply():
    e = Env()
    r = e.parts[1].handle({"op": "VOTE_REQUEST", "tx": 9, "key": "q", "value": 1})
    return r["vote"] == "VOTE_COMMIT" and e.recs("p1.wal") == ["VOTE_COMMIT"]


def fsync_every_record():
    calls, real = [], os.fsync
    os.fsync = lambda fd: (calls.append(fd), real(fd))[1]
    try:
        w = WriteAheadLog(os.path.join(tempfile.mkdtemp(), "x.wal"))
        for i in range(3):
            w.append({"rec": "A", "tx": i})
    finally:
        os.fsync = real
    return len(calls) >= 3


def torn_tail():
    p = os.path.join(tempfile.mkdtemp(), "x.wal")
    WriteAheadLog(p).append({"rec": "A", "tx": 1})
    with open(p, "a") as f:
        f.write('{"rec": "B"')                        # crash giữa lúc ghi
    w = WriteAheadLog(p)                              # reboot
    w.append({"rec": "C", "tx": 2}); w.append({"rec": "D", "tx": 3})
    return [r["rec"] for r in WriteAheadLog(p).read_all()] == ["A", "C", "D"]


def crash_in_ready():
    box, hit = {}, []
    e = Env({2: lambda: (setattr(box["e"].parts[2], "down", True), hit.append(1))})
    box["e"] = e
    e.parts[2].crash_after_vote = True
    out = e.coord.execute(7, W("z"))
    wait_for(lambda: hit)
    before = e.parts[2].store == {}
    e.parts[2].stop()
    e.parts[2] = e.new_part(2)                        # reboot từ WAL
    return out == "COMMIT" and before and wait_for(lambda: e.parts[2].store == {"z": 2}) and not e.parts[2].locks


def coord_crash_wait():
    e = Env()
    WriteAheadLog(e.wal("coord.wal")).append({"rec": "START_2PC", "tx": 8})
    e.parts[1].handle({"op": "VOTE_REQUEST", "tx": 8, "key": "k", "value": 1})
    e.coord.stop(); e.coord = e.new_coord()
    return wait_for(lambda: e.parts[1].tx[8]["state"] == "ABORT") and e.recs("coord.wal")[-1] == "GLOBAL_ABORT"


check(A, "Tất cả VOTE_COMMIT -> GLOBAL_COMMIT, dữ liệu được áp dụng", 1.5, commit_path)
check(A, "Một VOTE_ABORT -> GLOBAL_ABORT, rollback và nhả khóa", 1.5, abort_path)
check(A, "Participant không trả lời (timeout) -> ABORT", 1.0, timeout_path)

check(B, "Coordinator ghi START_2PC / GLOBAL_* TRƯỚC khi gửi", 1.0, wal_before_send)
check(B, "Participant ghi VOTE_* trước khi trả lời", 0.75, part_wal_before_reply)
check(B, "Ghi đồng bộ: fsync cho từng bản ghi", 0.75, fsync_every_record)
check(B, "Dòng WAL bị cắt dở không làm mất bản ghi ghi sau reboot", 0.5, torn_tail)

RC, OUT = run_main(["--demo", "--base-port", str(free_port(5)), "--keep-wal", os.path.join(tempfile.mkdtemp(), "wal")],
                   "verify_demo.log")
check(C, "Participant crash ở READY -> reboot, replay WAL, hỏi Coordinator, commit", 1.0, crash_in_ready)
check(C, "Coordinator crash ở WAIT -> reboot ghi GLOBAL_ABORT", 0.5, coord_crash_wait)
check(C, "Demo 4 process thật: VOTE_ABORT + crash/reboot đều đạt", 0.5,
      lambda: RC == 0 and "Tx 101 Aborted Cleanly" in OUT and "Recovery:" in OUT and "Tx 102 Committed" in OUT)

check(D, "DESIGN_REPORT.md: giới hạn blocking và cách phục hồi", 0.5,
      lambda: report_has("DESIGN_REPORT.md", 600, ["blocking"], ["phục hồi"], ["3PC"], ["WAL"]))
check(D, "Deliverable: file WAL (coordinator + 3 participant) và trace lỗi đã nộp", 0.5,
      lambda: all(read(f"logs/wal/{n}.wal").strip() for n in ("coord", "p1", "p2", "p3"))
      and "VOTE_ABORT" in read("logs/failure_injection_trace.log") and "CRASH" in read("logs/failure_injection_trace.log"))
finish("Lab 05 - Two-Phase Commit (2PC) Simulator", [(A, 40), (B, 30), (C, 20), (D, 10)])
