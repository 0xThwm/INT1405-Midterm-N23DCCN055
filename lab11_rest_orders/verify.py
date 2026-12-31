#!/usr/bin/env python3
"""Lab 11 - kiểm chứng theo rubric MIDTERM (thang 10).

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
import base64, urllib.error, urllib.request
import app as app_mod, jwt_utils, server, config, openapi_spec

A, B, C, D = ("RESTful Resource Design & HTTP Verb Semantics", "HATEOAS Hypermedia Links & State Transitions",
              "JWT Authentication Filter & Error Handling", "OpenAPI 3.0 Contract Specification & Documentation")
P = "/api/v1"
SRV, API, BASE = server.start(app_mod.Api(log=lambda s: None), port=0)


def call(method, path, token=None, body=None, raw=None, auth=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if auth or token:
        req.add_header("Authorization", auth or f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            b = r.read(); return r.status, dict(r.headers), json.loads(b) if b else None
    except urllib.error.HTTPError as e:
        b = e.read(); return e.code, dict(e.headers), json.loads(b) if b else None


def login(u):
    return call("POST", f"{P}/auth/token", body={"username": u, "password": u + "123"})[2]["access_token"]


ALICE, BOB, ADMIN = login("alice"), login("bob"), login("admin")
ITEMS = {"items": [{"sku": "PEN", "qty": 2, "price": 1.5}]}


def new():
    return call("POST", f"{P}/orders", ALICE, ITEMS)[2]


def follow(o, rel, token=None):
    return call(o["_links"][rel]["method"], o["_links"][rel]["href"], token or ALICE)


def crud():
    st, h, o = call("POST", f"{P}/orders", ALICE, ITEMS)
    u = f"{P}/orders/{o['id']}"
    g = call("GET", u, ALICE)
    p = call("PUT", u, ALICE, {"items": [{"sku": "INK", "qty": 1, "price": 4}]})
    p2 = call("PUT", u, ALICE, {"items": [{"sku": "INK", "qty": 1, "price": 4}]})
    d = call("DELETE", u, ALICE)
    return (st == 201 and h.get("Location") == u and g[0] == 200 and p[0] == 200 and p[2] == p2[2] and p[2]["total"] == 4
            and d[0] == 204 and call("GET", u, ALICE)[0] == 404 and call("DELETE", u, ALICE)[0] == 404)


def errors_4xx():
    bad = [call("POST", f"{P}/orders", ALICE, raw=b"{x"), call("POST", f"{P}/orders", ALICE, {"items": []})]
    for price in (b"NaN", b"Infinity", b"-1", b"1" + b"0" * 400):
        bad.append(call("POST", f"{P}/orders", ALICE, raw=b'{"items":[{"sku":"a","qty":1,"price":' + price + b"}]}"))
    m = call("PATCH", f"{P}/orders", ALICE, {})
    return (all(r[0] == 400 for r in bad) and call("GET", f"{P}/orders/99999", ALICE)[0] == 404
            and m[0] == 405 and "GET" in m[1].get("Allow", ""))


def links_per_state():
    o = new()
    s1 = set(o["_links"])
    o = follow(o, "pay")[2]; s2 = set(o["_links"])
    o = follow(o, "ship", ADMIN)[2]; s3 = set(o["_links"])
    base = {"self", "collection"}
    return s1 == base | {"update", "delete", "pay", "cancel"} and s2 == base | {"ship", "cancel"} and s3 == base


def transitions():
    o = new(); u = f"{P}/orders/{o['id']}"
    a = follow(o, "cancel")[2]
    ok = a["status"] == "CANCELLED" and call("POST", u + "/pay", ALICE)[0] == 409
    o = new(); u = f"{P}/orders/{o['id']}"
    ok &= call("POST", u + "/ship", ADMIN)[0] == 409 and call("POST", u + "/pay", ALICE)[0] == 200
    return ok and all(call(m, p, ALICE, b)[0] == 409 for m, p, b in
                      (("POST", u + "/pay", None), ("DELETE", u, None), ("PUT", u, ITEMS)))


def unauthorized():
    now = int(time.time())
    exp = jwt_utils.encode({"sub": "alice", "role": "customer", "exp": now - 1}, config.JWT_SECRET)
    forged = jwt_utils.encode({"sub": "alice", "role": "admin", "exp": now + 99}, b"wrong")
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()     # noqa: E731
    none = enc({"alg": "none"}) + "." + enc({"sub": "admin", "role": "admin", "exp": now + 99}) + "."
    rs = [call("GET", f"{P}/orders"), call("GET", f"{P}/orders", auth="Basic abc")]
    rs += [call("GET", f"{P}/orders", t) for t in (exp, forged, none, "a.b.c", ALICE[:-2] + "\u00e9")]
    return (all(r[0] == 401 and "WWW-Authenticate" in r[1] for r in rs)
            and call("POST", f"{P}/auth/token", body={"username": "alice", "password": "no"})[0] == 401)


def authorization():
    o = new(); u = f"{P}/orders/{o['id']}"
    call("POST", u + "/pay", ALICE)
    return call("GET", u, BOB)[0] == 403 and call("POST", u + "/ship", ALICE)[0] == 403


def spec_matches_routes():
    spec = openapi_spec.build_spec()
    declared = {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops}
    text = read("openapi.yaml")
    return (declared == {(m, p) for m, p, _, _ in app_mod.ROUTES} and openapi_spec.validate(spec) == []
            and text == openapi_spec.to_yaml(spec) and text.startswith('openapi: "3.0'))


def external_validator():
    """Nếu máy chấm có openapi-spec-validator thì dùng thêm; không có thì đã kiểm bằng validate() ở trên."""
    try:
        import yaml
        from openapi_spec_validator import validate
    except ImportError:
        return openapi_spec.validate(openapi_spec.build_spec()) == []
    validate(yaml.safe_load(read("openapi.yaml")))
    return True


check(A, "GET/POST/PUT/DELETE trên /api/v1/orders: 200/201+Location/204, PUT/DELETE idempotent", 2.0, crud)
check(A, "Mã lỗi 400 (kể cả NaN/số khổng lồ) / 404 / 405+Allow", 1.5, errors_4xx)
check(B, "_links đúng tập hành động ở mỗi trạng thái", 1.5, links_per_state)
check(B, "Chuyển trạng thái Pay/Ship/Cancel; sai trạng thái -> 409", 1.0, transitions)
check(C, "Thiếu / hết hạn / giả chữ ký / alg=none / ký tự lạ -> 401", 1.75, unauthorized)
check(C, "Phân quyền: đơn người khác và ship bởi khách -> 403", 0.75, authorization)
check(D, "openapi.yaml khớp đúng bảng route đang chạy", 0.75, spec_matches_routes)
check(D, "openapi.yaml hợp lệ OpenAPI 3.0", 0.25, external_validator)
RC, OUT = run_main(["--demo"], "verify_demo.log")
check(D, "Tài liệu API (README + DESIGN_REPORT)", 0.25,
      lambda: report_has("DESIGN_REPORT.md", 500, ["HATEOAS"], ["idempot"], ["401"], ["409"]) and "curl" in read("README.md"))
check(D, "Deliverable: logs/http_trace.log (nộp sẵn và chạy lại được)", 0.25,
      lambda: RC == 0 and all(k in t for t in (OUT, read("logs/http_trace.log")) for k in ("201 Created", "401", "409", "PAID")))
SRV.shutdown()
finish("Lab 11 - RESTful Order Management & OpenAPI", [(A, 35), (B, 25), (C, 25), (D, 15)])
