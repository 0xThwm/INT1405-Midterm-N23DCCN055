#!/usr/bin/env python3
"""Lab 04 - kiểm chứng theo rubric MIDTERM (thang 10).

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
import node as node_mod, transport
from node import BullyNode

A, B, C, D = ("Election Protocol Logic", "Automated Failure Detection", "Execution Trace Output", "Design Report")


def cluster(**kw):
    base = free_port(8)
    ns = {p: BullyNode(p, base_port=base, heartbeat=0.1, rpc_timeout=0.3, coord_wait=1.0, **kw).start() for p in range(1, 6)}
    return base, ns


def agree(ns, pids, leader):
    return wait_for(lambda: all(ns[p].leader == leader for p in pids))


def stop(ns):
    for x in ns.values():
        x.stop()


def crash_p5():
    _, ns = cluster(quiet=True); ns[5].stop()
    ok = agree(ns, (1, 2, 3, 4), 4); stop(ns); return ok


def crash_two():
    _, ns = cluster(quiet=True); ns[5].stop(); ns[4].stop()
    ok = agree(ns, (1, 2, 3), 3); stop(ns); return ok


def lowest_initiates():
    _, ns = cluster(quiet=True); ns[1].start_election()
    ok = agree(ns, range(1, 6), 5); stop(ns); return ok


def recovered_bullies_back():
    base, ns = cluster(quiet=True); time.sleep(0.4); ns[5].stop()
    first = agree(ns, (1, 2, 3, 4), 4)
    ns[5] = BullyNode(5, base_port=base, heartbeat=0.1, rpc_timeout=0.3, coord_wait=1.0, quiet=True).start()
    ok = first and agree(ns, range(1, 6), 5); stop(ns); return ok


check(A, "Kill P5 -> P1..P4 cùng nhận P4 làm leader", 1.5, crash_p5)
check(A, "Kill P5 và P4 -> P1..P3 cùng nhận P3", 1.0, crash_two)
check(A, "P1 khởi động bầu cử khi mọi node sống -> P5 vẫn thắng", 0.75, lowest_initiates)
check(A, "Edge case: P5 hồi phục giành lại leader, không còn hai leader", 0.75, recovered_bullies_back)

RC, OUT = run_main(["--demo", "--base-port", str(free_port(8))], "verify_demo.log")


def healthy_no_election():
    buf = io.StringIO()
    real = sys.stdout
    sys.stdout = buf
    try:
        _, ns = cluster(); time.sleep(1.5); stop(ns)
    finally:
        sys.stdout = real
    return "Initiating Election" not in buf.getvalue() and all(n.leader == 5 for n in ns.values())


def auto_detect_fast():
    _, ns = cluster(quiet=True); time.sleep(0.4)
    t = time.time(); ns[5].stop()
    ok = agree(ns, (1, 2, 3, 4), 4) and time.time() - t < 5; stop(ns); return ok


check(B, "Heartbeat tự phát hiện P5 chết và bầu lại P4 trong < 5 s, không can thiệp", 2.0, auto_detect_fast)
check(B, "Leader khỏe -> không có bầu cử sai", 0.5, healthy_no_election)
check(B, "Demo 5 process thật: log 'Timeout detected!' và kết thúc exit 0", 0.5,
      lambda: RC == 0 and "Timeout detected! Initiating Election" in OUT)

check(C, "Trace có thông điệp ELECTION", 0.5, lambda: re.search(r"\[P\d\] Send ELECTION -> P\d", OUT) and "Recv ELECTION -> Reply OK" in OUT)
check(C, "Trace có thông điệp OK được nhận", 0.5, lambda: re.search(r"\[P\d\] Recv OK from P4", OUT))
check(C, "Trace có COORDINATOR: P4 phát cho P1, P2, P3", 0.5, lambda: "[P4] Broadcast COORDINATOR victory to P1, P2, P3" in OUT)
check(C, "Deliverable: logs/election_trace.log đã nộp, ghi đúng kịch bản", 0.5,
      lambda: all(k in read("logs/election_trace.log") for k in ("P5 terminated", "ELECTION", "Recv OK", "COORDINATOR")))

check(D, "DESIGN_REPORT.md + bản PDF 2 trang", 0.3,
      lambda: report_has("DESIGN_REPORT.md", 700, ["bully"], ["kiến trúc"])
      and len(re.findall(rb"/Type\s*/Page\b", open("DESIGN_REPORT.pdf", "rb").read())) == 2)
check(D, "Báo cáo phân tích độ phức tạp thông điệp", 0.35,
      lambda: report_has("DESIGN_REPORT.md", 1, ["O(N²)", "O(N^2)"], ["O(N)"]))
check(D, "Báo cáo phân tích edge case (hồi phục, split-brain, leader treo)", 0.35,
      lambda: report_has("DESIGN_REPORT.md", 1, ["hồi phục"], ["split-brain"], ["treo"]))
finish("Lab 04 - Distributed Leader Election Simulator", [(A, 40), (B, 30), (C, 20), (D, 10)])
