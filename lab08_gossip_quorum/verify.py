#!/usr/bin/env python3
"""Lab 08 - kiểm chứng theo rubric MIDTERM (thang 10).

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
import multiprocessing as mp
from client import QuorumClient, QuorumError
from node import run_replica
from store import validate_quorum

A, B, C, D = ("Gifford Quorum Voting", "Anti-Entropy Sync Logic", "Tombstone Handling", "Documentation")


def cluster(interval=2.0, quiet=True):
    base = free_port(6)
    procs = {i: mp.Process(target=run_replica, args=(i, base, interval, quiet), daemon=True) for i in range(1, 6)}
    for p in procs.values():
        p.start()
    c = QuorumClient(base_port=base, verbose=False)
    assert wait_for(lambda: all(c.dump(i) is not None for i in range(1, 6))), "không khởi động được 5 replica"
    return c, procs


def kill(procs, *ids):
    for i in ids or list(procs):
        procs[i].terminate(); procs[i].join(timeout=5)


def rejects(nr, nw):
    try:
        validate_quorum(5, nr, nw)
    except ValueError:
        return True
    return False


def configurable():
    c, p = cluster(interval=60)
    try:
        for nr, nw in ((1, 5), (3, 3), (2, 4)):
            k = f"k{nr}{nw}"
            c.write(k, k, nw=nw, nr=nr)
            holders = sum(1 for i in range(1, 6) if k in c.dump(i))
            if holders != nw or c.read(k, nr=nr, nw=nw, prefer=[5, 4, 3, 2, 1]) != k:
                return False
        return rejects(2, 3) and rejects(3, 2) and not rejects(3, 3)
    finally:
        kill(p)


def highest_version_wins():
    c, p = cluster(interval=60)
    try:
        c.write("k", "old", nw=3, nr=3, prefer=[1, 2, 3])
        c.write("k", "new", nw=3, nr=3, prefer=[3, 4, 5])
        return c.read("k", nr=3, nw=3, prefer=[1, 2, 4]) == "new"    # S1,S2 giữ bản cũ
    finally:
        kill(p)


def concurrent_writes():
    c, p = cluster(interval=60)
    try:
        for n in range(10):
            got = {}
            ts = [threading.Thread(target=lambda v: got.update({v: c.write(f"c{n}", v, nw=3, nr=3)}), args=(v,)) for v in "ab"]
            [t.start() for t in ts]; [t.join() for t in ts]
            if len(got) != 2 or got["a"] == got["b"]:                  # mỗi ghi được ACK phải có version riêng
                return False
        return True
    finally:
        kill(p)


def tolerance():
    c, p = cluster(interval=60)
    try:
        kill(p, 4, 5); c.write("k", 1, nw=3, nr=3); kill(p, 3)
        try:
            c.write("k", 2, nw=3, nr=3)
        except QuorumError:
            return True
        return False
    finally:
        kill(p)


def converge():
    c, p = cluster()                                                  # chu kỳ 2 s đúng đề
    try:
        c.write("g", "v", nw=3, nr=3, prefer=[1, 2, 3])
        stale = [i for i in (4, 5) if "g" not in c.dump(i)]
        return bool(stale) and wait_for(lambda: all("g" in c.dump(i) for i in range(1, 6)), 30)
    finally:
        kill(p)


def tombstone():
    c, p = cluster(interval=0.3)
    try:
        c.write("t", "v", nw=3, nr=3)
        wait_for(lambda: all("t" in c.dump(i) for i in range(1, 6)), 20)
        c.delete("t", nw=3, nr=3, prefer=[1, 2, 3])
        quorum_hidden = c.read("t", nr=3, nw=3, prefer=[3, 4, 5]) is None
        spread = wait_for(lambda: all(c.dump(i)["t"]["is_tombstone"] for i in range(1, 6)), 20)
        time.sleep(1.5)                                               # thêm vài vòng gossip: không được hồi sinh
        return quorum_hidden and spread and all(c.dump(i)["t"]["is_tombstone"] for i in range(1, 6))
    finally:
        kill(p)


if __name__ == "__main__":
    check(A, "NR/NW cấu hình được (1/5, 3/3, 2/4); cấu hình sai luật bị từ chối", 1.25, configurable)
    check(A, "Đọc trả bản có version cao nhất", 1.0, highest_version_wins)
    check(A, "Hai ghi đồng thời không mất ghi đã ACK", 0.5, concurrent_writes)
    check(A, "Chịu lỗi N-NW = 2: chết 2 vẫn ghi, chết 3 bị từ chối", 0.75, tolerance)
    RC, OUT = run_main(["--demo", "--base-port", str(free_port(6))], "verify_demo.log")
    check(B, "Replica lỡ quorum hội tụ nhờ gossip chu kỳ 2 s", 2.0, converge)
    check(B, "Trace Push-Pull giữa các peer ngẫu nhiên trong demo", 0.5,
          lambda: RC == 0 and len(set(re.findall(r"S\d initiates Push-Pull Anti-Entropy with S\d", OUT))) >= 3)
    check(B, "Chu kỳ gossip mặc định đúng 2 giây", 0.5, lambda: __import__("config").GOSSIP_INTERVAL == 2.0)
    check(C, "Xóa bằng tombstone lan đủ 5 node và không hồi sinh", 2.0, tombstone)
    check(C, "Trace tombstone hội tụ trong demo", 0.5, lambda: "Tombstone" in OUT and "converged" in OUT)
    check(D, "DESIGN_REPORT.md tóm tắt kiến trúc và hành vi hội tụ", 0.4,
          lambda: report_has("DESIGN_REPORT.md", 600, ["kiến trúc"], ["hội tụ"], ["tombstone"], ["O(log N)"]))
    check(D, "Mã nguồn có docstring/chú thích ở các module chính", 0.3,
          lambda: all(read(f).count("#") + read(f).count('"""') // 2 >= 4 for f in ("client.py", "node.py", "store.py")))
    check(D, "Deliverable: logs/convergence_tombstone_trace.log đã nộp", 0.3,
          lambda: all(k in read("logs/convergence_tombstone_trace.log") for k in ("Push-Pull", "Tombstone", "converged")))
    finish("Lab 08 - Distributed Gossip & Quorum KV Store", [(A, 35), (B, 30), (C, 25), (D, 10)])
