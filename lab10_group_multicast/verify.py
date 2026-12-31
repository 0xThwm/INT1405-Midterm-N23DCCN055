#!/usr/bin/env python3
"""Lab 10 - kiểm chứng theo rubric MIDTERM (thang 10).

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
import datetime as dt
from abac import Request, default_policy
from group_client import GroupClient
from key_holder import KeyHolder, encrypt_mcast
from key_server import KeyServer, serve
from lkh_tree import LKHTree
from crypto import leaf_key_from_secret

A, B, C, D = ("LKH Binary Tree & Rekeying Logic", "AES Multicast Encryption & Decryption",
              "ABAC Policy Engine Evaluation", "Code Structure & Design Report")
LK = lambda m: leaf_key_from_secret(f"m{m}".encode())          # noqa: E731


def group(members, cap=8):
    t = LKHTree(cap, LK)
    t.bootstrap(members)
    hs = {}
    for m in members:
        hs[m] = KeyHolder(t.leaf_of[m], LK(m)); hs[m].apply_blocks(0, t.path_blocks(m))
    return t, hs


def synced(t, hs, members):
    return all(hs[m].root() == t.root() for m in members)


def join_forward_secrecy():
    t, hs = group([1, 2, 4, 5, 6, 7, 8])
    old = encrypt_mcast(t, 1, "before join")
    r = t.join(3)
    for m in hs:
        hs[m].apply_blocks(r["epoch"], r["broadcast"])
    hs[3] = KeyHolder(r["leaf"], LK(3))
    hs[3].apply_blocks(r["epoch"], r["unicast"] + r["broadcast"])
    return synced(t, hs, hs) and hs[3].decrypt_mcast(old) is None and len(r["broadcast"]) <= t.h


def leave_backward_secrecy():
    t, hs = group(list(range(1, 9)))
    r = t.leave(7)
    gone = hs.pop(7)
    gone.apply_blocks(r["epoch"], r["blocks"])                 # kẻ rời nhóm nghe lén được mọi khối rekey
    for m in hs:
        hs[m].apply_blocks(r["epoch"], r["blocks"])
    new = encrypt_mcast(t, 1, "after leave")
    return synced(t, hs, hs) and gone.root() != t.root() and gone.decrypt_mcast(new) is None


def random_churn():
    rng = random.Random(1)
    t, hs = group(list(range(1, 9)))
    gone = {}                                                  # thành viên ĐANG ở ngoài nhóm
    for _ in range(100):
        out = [m for m in range(1, 9) if m not in hs]
        if out and (rng.random() < 0.5 or len(hs) < 3):
            m = rng.choice(out)
            r = t.join(m)
            gone.pop(m, None)                                  # vào lại = lại là thành viên hợp lệ
            for h in hs.values():
                h.apply_blocks(r["epoch"], r["broadcast"])
            hs[m] = KeyHolder(r["leaf"], LK(m)); hs[m].apply_blocks(r["epoch"], r["unicast"])
        else:
            m = rng.choice(sorted(hs))
            r = t.leave(m)
            gone[m] = hs.pop(m)
            for h in list(hs.values()) + list(gone.values()):
                h.apply_blocks(r["epoch"], r["blocks"])
        msg = encrypt_mcast(t, 0, "x")
        if not synced(t, hs, hs) or any(g.decrypt_mcast(msg) is not None for g in gone.values()):
            return False
    return True


def logarithmic():
    for n in (8, 64, 1024):
        t = LKHTree(n, LK); t.bootstrap(list(range(1, n + 1)))
        if len(t.leave(1)["blocks"]) != 2 * t.h - 1:
            return False
    return True


def socket_group():
    port = free_port(2)
    roles = {i: ("Publisher" if i <= 2 else "Subscriber") for i in range(1, 9)}
    srv = KeyServer(8, roles, verbose=False)
    srv.clock = lambda: dt.time(10, 0)
    srv.bootstrap([])
    tcp = serve(srv, port)
    cs = {i: GroupClient(i, port, verbose=False) for i in roles}
    assert all(cs[i].join() for i in roles)
    assert all(cs[i].wait_epoch(srv.tree.epoch) for i in roles)
    return srv, tcp, cs


def aes_multicast():
    srv, tcp, cs = socket_group()
    try:
        ok, _ = cs[1].send("SECRET-PAYLOAD")
        got = all(cs[i].wait_inbox(1) and cs[i].inbox[-1] == (1, "SECRET-PAYLOAD") for i in range(1, 9))
        wire = json.dumps(srv.wire[-1])
        return ok and got and "SECRET-PAYLOAD" not in wire and len(srv.tree.root()[1]) == 32
    finally:
        tcp.shutdown()


def gcm_tamper():
    import base64
    t, hs = group(list(range(1, 9)))
    m = encrypt_mcast(t, 1, "hello")
    raw = bytearray(base64.b64decode(m["blob"])); raw[-1] ^= 1
    return (hs[2].decrypt_mcast(m) == b"hello" and hs[2].decrypt_mcast({**m, "blob": base64.b64encode(raw).decode()}) is None
            and hs[2].decrypt_mcast({**m, "sender": 2}) is None)          # AAD gắn người gửi


def live_secrecy():
    srv, tcp, cs = socket_group()
    try:
        cs[7].leave()
        assert all(cs[i].wait_epoch(srv.tree.epoch) for i in range(1, 9) if i != 7)
        cs[1].send("after-7-left")
        return (all(cs[i].wait_inbox(1) for i in (2, 3, 4, 5, 6, 8)) and cs[7].try_decrypt(srv.wire[-1]) is None)
    finally:
        tcp.shutdown()


def policy_table():
    p = default_policy()
    ev = lambda role, act, h, m=0: p.evaluate(Request({"role": role}, act, dt.time(h, m)))[0]   # noqa: E731
    return (ev("Publisher", "multicast", 8) and ev("Publisher", "multicast", 18) and not ev("Publisher", "multicast", 7, 59)
            and not ev("Publisher", "multicast", 18, 1) and not ev("Subscriber", "multicast", 10)
            and not ev("Publisher", "delete", 10))


def enforced_before_dispatch():
    srv, tcp, cs = socket_group()
    try:
        n = len(srv.wire)
        denied = not cs[5].send("x")[0]
        srv.clock = lambda: dt.time(22, 0)
        denied2 = not cs[1].send("y")[0]
        return denied and denied2 and len(srv.wire) == n          # không có gói nào được phát
    finally:
        tcp.shutdown()


check(A, "JOIN: rekey <= h khối, người mới không đọc được tin cũ", 1.0, join_forward_secrecy)
check(A, "LEAVE: người rời (dù bắt được mọi khối rekey) không đọc được tin mới", 1.0, leave_backward_secrecy)
check(A, "100 lượt join/leave ngẫu nhiên vẫn đồng bộ và an toàn", 0.75, random_churn)
check(A, "Chi phí leave = 2h-1 khối (O(log N)) với N = 8, 64, 1024", 0.75, logarithmic)
check(B, "8 client qua socket giải mã đúng, trên dây chỉ có bản mã AES-256-GCM", 1.5, aes_multicast)
check(B, "Sửa bản mã hoặc đổi người gửi -> GCM từ chối", 0.75, gcm_tamper)
check(B, "Client đã LEAVE (socket thật) không giải mã được multicast sau đó", 0.75, live_secrecy)
check(C, "Bảng quyết định Subject / Action / Time, gồm biên 08:00 và 18:00", 1.25, policy_table)
check(C, "Policy được kiểm TRƯỚC khi phát: bị từ chối thì không có gói nào", 1.25, enforced_before_dispatch)

RC, OUT = run_main(["--demo", "--port", str(free_port(2))], "verify_demo.log")
check(D, "DESIGN_REPORT.md có checklist xác minh forward/backward secrecy", 0.4,
      lambda: report_has("DESIGN_REPORT.md", 600, ["forward secrecy"], ["backward secrecy"], ["checklist"], ["ABAC"]))
check(D, "Mã tách module (cây khóa / server / client / policy)", 0.3,
      lambda: all(os.path.exists(f) for f in ("lkh_tree.py", "key_server.py", "group_client.py", "abac.py")))
check(D, "Deliverable: trace forward/backward secrecy (nộp sẵn và chạy lại được)", 0.3,
      lambda: RC == 0 and all("không giải mã được M0" in t and "không giải mã được M2" in t and "FAIL" not in t
                              for t in (OUT, read("logs/secrecy_trace.log"))))
finish("Lab 10 - Secure Group Multicast & ABAC Policy Simulator", [(A, 35), (B, 30), (C, 25), (D, 10)])
