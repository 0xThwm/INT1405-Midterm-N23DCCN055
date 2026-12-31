#!/usr/bin/env python3
"""Lab 09 - kiểm chứng theo rubric MIDTERM (thang 10).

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
from client import SecureClient
from config import DEFAULT_SECRETS
from crypto import b64d, b64e, long_term_key, seal, unseal
from demo import run_kdc, run_server
from errors import AuthError, RPCError
from wire import recv_msg, send_msg

A, B, C, D = ("KDC Handshake & Ticket Generation", "AES Encryption & HMAC Channel Security",
              "Nonce Replay Mitigation", "Documentation & Code Structure")


def up(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
        return True
    except OSError:
        return False


def new_client(kp, sp, name="Alice", secret=None):
    return SecureClient(name, long_term_key(name, secret or DEFAULT_SECRETS[name]), kp, sp, verbose=False)


def raises(fn, *excs):
    try:
        fn()
    except excs:
        return True
    return False


def main():
    kp = free_port(3); sp = kp + 1
    procs = [mp.Process(target=run_kdc, args=(kp,), daemon=True), mp.Process(target=run_server, args=(sp,), daemon=True)]
    for p in procs:
        p.start()
    assert wait_for(lambda: up(kp) and up(sp)), "KDC/Server không khởi động"
    alice = new_client(kp, sp)

    def ns_flow():
        alice.connect("Bob")
        return len(alice.k_ab) == 32 and alice.call("Write", "Balance", 500) == "OK" and alice.call("Read", "Balance") == 500

    def ticket_opaque_and_bound():
        t = json.loads(unseal(long_term_key("Bob", DEFAULT_SECRETS["Bob"]), alice.ticket, b"ticket"))
        return (b64d(t["k"]) == alice.k_ab and t["from"] == "Alice" and t["exp"] > time.time()
                and raises(lambda: unseal(long_term_key("Alice", DEFAULT_SECRETS["Alice"]), alice.ticket, b"ticket"), AuthError))

    def wrong_password():
        return raises(lambda: new_client(kp, sp, secret=b"sai").connect("Bob"), AuthError, RPCError)

    def forged_ticket():
        with socket.create_connection(("127.0.0.1", sp), timeout=5) as s:
            send_msg(s, {"type": "HELLO", "ticket": b64e(os.urandom(128))})
            return recv_msg(s)["type"] == "ERROR"

    def ticket_without_key():
        with socket.create_connection(("127.0.0.1", sp), timeout=5) as s:
            send_msg(s, {"type": "HELLO", "ticket": b64e(alice.ticket)})
            if recv_msg(s)["type"] != "CHALLENGE":
                return False
            send_msg(s, {"type": "RESPONSE", "blob": b64e(os.urandom(80))})
            return recv_msg(s)["type"] == "ERROR"

    def encrypted_on_wire():
        alice.call("Write", "secretfield", "TOPSECRET-VALUE")
        blob = b64d(json.loads(alice.last_frame[4:])["blob"])
        return b"TOPSECRET" not in blob and b"secretfield" not in blob and (len(blob) - 48) % 16 == 0

    def cbc_random_iv_and_real_aes():
        import aes
        k = bytes(range(16))
        fips = aes.aes_cbc_encrypt(k, bytes(16), bytes.fromhex("00112233445566778899aabbccddeeff"))[:16]
        a, b = seal(os.urandom(32), b"x" * 32, b"t"), seal(os.urandom(32), b"x" * 32, b"t")
        return fips.hex() == "69c4e0d86a7b0430d8cdb78070b4c55a" and a[:16] != b[:16]

    def every_bit_flip_detected():
        key = os.urandom(32)
        m = seal(key, b"hello", b"rpc-req")
        return all(raises(lambda: unseal(key, m[:i] + bytes([m[i] ^ 1]) + m[i + 1:], b"rpc-req"), AuthError) for i in range(len(m)))

    def tamper_live():
        alice.call("Write", "Balance", 600)
        bad = bytearray(alice.last_frame)
        i = bad.index(b'"blob": "') + 30
        bad[i] = ord("A") if bad[i] != ord("A") else ord("B")
        alice.sock.sendall(bytes(bad))
        return recv_msg(alice.sock)["type"] == "ERROR"

    def replay(new_conn):
        alice.connect("Bob")
        alice.call("Write", "Balance", 700)
        captured = alice.last_frame
        if new_conn:
            alice.connect("Bob")
        alice.sock.sendall(captured)
        return "REPLAY" in recv_msg(alice.sock).get("reason", "")

    def stale_timestamp():
        alice.connect("Bob")
        body = {"method": "Read", "args": ["Balance"], "nonce": os.urandom(16).hex(), "ts": time.time() - 3600}
        send_msg(alice.sock, {"type": "RPC", "blob": b64e(seal(alice.k_ab, json.dumps(body).encode(), b"rpc-req"))})
        return recv_msg(alice.sock)["type"] == "ERROR"

    check(A, "Needham-Schroeder đầy đủ qua 3 process, cấp K_AB, RPC chạy được", 2.0, ns_flow)
    check(A, "Ticket mã hóa bằng khóa Bob, gắn tên + hạn; Alice không mở được", 0.5, ticket_opaque_and_bound)
    check(A, "Sai mật khẩu / ticket giả / có ticket nhưng không có K_AB đều bị chặn", 1.0,
          lambda: wrong_password() and forged_ticket() and ticket_without_key())
    check(B, "Payload trên đường truyền không lộ bản rõ (AES-CBC)", 1.0, encrypted_on_wire)
    check(B, "AES đúng vector FIPS-197, IV ngẫu nhiên", 0.5, cbc_random_iv_and_real_aes)
    check(B, "Lật bất kỳ byte nào -> HMAC-SHA256 phát hiện", 1.0, every_bit_flip_detected)
    check(B, "Gói bị sửa gửi tới server thật bị từ chối", 0.5, tamper_live)
    check(C, "Replay cùng kết nối bị phát hiện bằng nonce", 1.0, lambda: replay(False))
    check(C, "Replay sang kết nối mới bị phát hiện", 1.0, lambda: replay(True))
    check(C, "Gói quá hạn (timestamp cũ) bị từ chối", 0.5, stale_timestamp)
    for p in procs:
        p.terminate()

    rc, out = run_main(["--demo", "--kdc-port", str(free_port(3)), "--server-port", str(free_port(3))], "verify_demo.log")
    check(D, "SECURITY_REPORT.md: mô hình đe dọa, giao thức, giới hạn", 0.4,
          lambda: report_has("SECURITY_REPORT.md", 600, ["Needham"], ["Denning"], ["đe dọa"], ["giới hạn"]))
    check(D, "Mã tách module (kdc / client / server / crypto)", 0.3,
          lambda: all(os.path.exists(f) for f in ("kdc.py", "client.py", "server.py", "crypto.py")))
    check(D, "Deliverable: trace RPC mã hóa + xác thực (nộp sẵn và chạy lại được)", 0.3,
          lambda: rc == 0 and all(k in t for t in (out, read("logs/secure_rpc_trace.log"))
                                  for k in ("Ticket_Bob", "AES-CBC ciphertext=", "HMAC", "REPLAY DETECTED")))
    finish("Lab 09 - Secure RPC & KDC Authentication Proxy", [(A, 35), (B, 30), (C, 25), (D, 10)])


if __name__ == "__main__":
    main()
