#!/usr/bin/env python3
"""Bo cham tu dong Lab 11 - RESTful Order Service & OpenAPI (stdlib; dung PyYAML neu co de doc YAML).

Chay:  python3 grade.py          (hoac ./run_grader.sh)
Rubric (Lecture 11, slide 39): REST resource design & HTTP verb semantics 35 | HATEOAS links & state transitions 25 |
JWT authentication filter & error handling 25 | OpenAPI 3.0 contract & documentation 15.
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

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA: list = []
P = "/api/v1"
ITEMS = {"items": [{"sku": "BOOK-1", "qty": 2, "price": 9.5}]}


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


class Fx:
    """Api trong process, dong ho gia, log duoc thu lai; co san token alice/bob/admin."""

    def __init__(self):
        import config
        from app import Api
        self.config = config
        self.now = 1_000_000.0
        self.logs: list = []
        self.api = Api(clock=lambda: self.now, log=self.logs.append)
        self.tok = {u: self.login(u, p) for u, p in (("alice", "alice123"), ("bob", "bob123"), ("admin", "admin123"))}

    def login(self, u, p):
        r = self.api.handle("POST", f"{P}/auth/token", {}, json.dumps({"username": u, "password": p}).encode())
        return r.body["access_token"]

    def req(self, method, path, user=None, body=None, token=None, headers=None):
        h = dict(headers or {})
        if user or token:
            h["Authorization"] = f"Bearer {token or self.tok[user]}"
        raw = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        return self.api.handle(method, path, h, raw)

    def order(self, user="alice", items=None):
        return self.req("POST", f"{P}/orders", user, items or ITEMS).body

    def at_state(self, state, user="alice"):
        o = self.order(user)
        oid = o["id"]
        if state in ("PAID", "SHIPPED"):
            self.req("POST", f"{P}/orders/{oid}/pay", user)
        if state == "SHIPPED":
            self.req("POST", f"{P}/orders/{oid}/ship", "admin")
        if state == "CANCELLED":
            self.req("POST", f"{P}/orders/{oid}/cancel", user)
        return oid

    def rels(self, oid, user="alice"):
        return set(self.req("GET", f"{P}/orders/{oid}", user).body["_links"])


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


# ------------------------------------------------------------------ A. REST resource design & verb semantics (35)
def grade_rest():
    c = Crit("RESTful resource design & HTTP verb semantics", 35)

    def create():
        f = Fx()
        r = f.req("POST", f"{P}/orders", "alice", ITEMS)
        return (r.status == 201 and r.headers.get("Location") == f"{P}/orders/{r.body['id']}" and r.body["status"] == "CREATED"
                and r.body["total"] == 19.0 and r.body["owner"] == "alice")
    c.check("POST /orders -> 201 Created + Location, trang thai CREATED, tong tien dung, chu don = nguoi goi", 4, create)

    def listing():
        f = Fx()
        f.order("alice")
        f.order("bob")
        a, adm = f.req("GET", f"{P}/orders", "alice"), f.req("GET", f"{P}/orders", "admin")
        return a.status == 200 and a.body["count"] == 1 and adm.body["count"] == 2 and len(adm.body["items"]) == 2
    c.check("GET /orders -> 200; khach chi thay don cua minh, admin thay tat ca; co 'count'", 4, listing)

    def getone():
        f = Fx()
        oid = f.order()["id"]
        return (f.req("GET", f"{P}/orders/{oid}", "alice").status == 200 and f.req("GET", f"{P}/orders/9999", "alice").status == 404
                and f.req("GET", f"{P}/orders/abc", "alice").status == 404 and f.req("GET", f"{P}/nothing", "alice").status == 404)
    c.check("GET /orders/{id}: 200; id khong ton tai / khong phai so / route la -> 404", 4, getone)

    def put():
        f = Fx()
        oid = f.order()["id"]
        r = f.req("PUT", f"{P}/orders/{oid}", "alice", {"items": [{"sku": "X", "qty": 3, "price": 2}]})
        same = f.req("PUT", f"{P}/orders/{oid}", "alice", {"items": [{"sku": "X", "qty": 3, "price": 2}]})   # idempotent
        f.req("POST", f"{P}/orders/{oid}/pay", "alice")
        late = f.req("PUT", f"{P}/orders/{oid}", "alice", ITEMS)
        return (r.status == 200 and r.body["total"] == 6 and [i["sku"] for i in r.body["items"]] == ["X"]
                and same.status == 200 and same.body["total"] == 6 and late.status == 409)
    c.check("PUT thay toan bo items, tinh lai tong, idempotent (goi lai cung ket qua); da PAID -> 409", 5, put)

    def delete():
        f = Fx()
        o1 = f.order()["id"]
        r1 = f.req("DELETE", f"{P}/orders/{o1}", "alice")
        r2 = f.req("DELETE", f"{P}/orders/{o1}", "alice")
        paid, shipped = f.at_state("PAID"), f.at_state("SHIPPED")
        c1 = f.req("DELETE", f"{P}/orders/{paid}", "alice")
        c2 = f.req("DELETE", f"{P}/orders/{shipped}", "alice")
        canc = f.at_state("CANCELLED")
        c3 = f.req("DELETE", f"{P}/orders/{canc}", "alice")
        return (r1.status == 204 and r1.body is None and r2.status == 404 and c1.status == 409 and c2.status == 409
                and "paid" in c1.body["error"]["message"].lower() and c3.status == 204
                and f.req("GET", f"{P}/orders/{o1}", "alice").status == 404)
    c.check("DELETE: 204 khong body; lan 2 -> 404 (idempotent); PAID/SHIPPED -> 409; CANCELLED xoa duoc", 5, delete)

    def validation():
        f = Fx()
        bad = [{}, {"items": []}, {"items": "x"}, {"items": [1]}, {"items": [{"sku": "a", "qty": 0, "price": 1}]},
               {"items": [{"sku": "a", "qty": 1.5, "price": 1}]}, {"items": [{"sku": "a", "qty": True, "price": 1}]},
               {"items": [{"sku": "a", "qty": "2", "price": 1}]}, {"items": [{"sku": "  ", "qty": 1, "price": 1}]},
               {"items": [{"sku": "a", "qty": 1, "price": -0.01}]}, {"items": [{"qty": 1, "price": 1}]}, [1, 2], b"{broken", b""]
        rs = [f.req("POST", f"{P}/orders", "alice", b) for b in bad]
        multi = f.req("POST", f"{P}/orders", "alice", {"items": [{"sku": "", "qty": 0, "price": -1}]})
        return (all(r.status == 400 for r in rs) and len(multi.body["error"].get("details", [])) >= 3
                and f.req("PUT", f"{P}/orders/{f.order()['id']}", "alice", {"items": []}).status == 400)
    c.check("400 Bad Request cho 14 kieu du lieu sai (JSON hong, kieu sai, qty<1, gia am...); 'details' liet ke tung loi", 4, validation)

    def r405():
        f = Fx()
        oid = f.order()["id"]
        a = f.req("PATCH", f"{P}/orders", "alice")
        b = f.req("PUT", f"{P}/orders", "alice", ITEMS)
        d = f.req("DELETE", f"{P}/orders/{oid}/pay", "alice")
        ok = (a.status == 405 and "GET" in a.headers.get("Allow", "") and "POST" in a.headers.get("Allow", "")
              and b.status == 405 and d.status == 405 and "POST" in d.headers.get("Allow", ""))
        q = f.req("GET", f"{P}/orders/{oid}?expand=1", "alice").status == 200
        t = f.req("GET", f"{P}/orders/{oid}/", "alice").status == 200
        return ok and q and t
    c.check("405 + header Allow cho method khong ho tro tren duong dan co that; bo qua query string va dau '/' cuoi", 3, r405)

    def envelope():
        f = Fx()
        e = f.req("GET", f"{P}/orders/9999", "alice").body
        return (isinstance(e.get("error"), dict) and e["error"]["status"] == 404 and isinstance(e["error"]["message"], str)
                and "_links" in f.order())
    c.check("loi co phong bi thong nhat {error:{status,message}}", 1, envelope)

    def trace():
        f = Fx()
        oid = f.order()["id"]
        f.req("GET", f"{P}/orders/{oid}", "alice")
        f.req("POST", f"{P}/orders/{oid}/pay", "alice")
        f.req("DELETE", f"{P}/orders/{oid}", "alice")
        t = "\n".join(f.logs)
        return all(re.search(p, t) for p in (
            rf"\[HTTP GET {P}/orders/{oid}\] -> 200 OK \| Payload \+ HATEOAS _links returned\.",
            rf"\[HTTP POST {P}/orders/{oid}/pay\] -> 200 OK \| JWT Validated \| State Updated to PAID\.",
            rf"\[HTTP DELETE {P}/orders/{oid}\] -> 409 Conflict \| Cannot delete paid order"))
    c.check("trace server khop 3 dong mau slide 39 (GET / pay / DELETE 409)", 2, trace)

    def real_http():
        import server
        srv, _api, base = server.start(port=0)
        try:
            def call(m, p, tok=None, body=None):
                rq = urllib.request.Request(base + p, data=None if body is None else json.dumps(body).encode(), method=m)
                if tok:
                    rq.add_header("Authorization", f"Bearer {tok}")
                try:
                    with urllib.request.urlopen(rq, timeout=5) as r:
                        return r.status, dict(r.headers), r.read()
                except urllib.error.HTTPError as e:
                    return e.code, dict(e.headers), e.read()
            st, h, b = call("POST", f"{P}/auth/token", body={"username": "alice", "password": "alice123"})
            tok = json.loads(b)["access_token"]
            s1, h1, b1 = call("POST", f"{P}/orders", tok, ITEMS)
            oid = json.loads(b1)["id"]
            s2, h2, b2 = call("DELETE", f"{P}/orders/{oid}", tok)
            s3, h3, b3 = call("PATCH", f"{P}/orders/{oid}", tok, {})
            s4, h4, b4 = call("GET", f"{P}/orders")
            return (s1 == 201 and h1.get("Location") == f"{P}/orders/{oid}" and "json" in h1.get("Content-Type", "")
                    and s2 == 204 and b2 == b"" and s3 == 405 and "Allow" in h3 and s4 == 401 and "WWW-Authenticate" in h4)
        finally:
            srv.shutdown()
            srv.server_close()
    c.check("qua HTTP that (http.server): 201+Location, 204 khong body, 405+Allow, 401+WWW-Authenticate, Content-Type JSON", 3, real_http)


# ------------------------------------------------------------------ B. HATEOAS & state transitions (25)
def grade_hateoas():
    c = Crit("HATEOAS hypermedia links & state transitions", 25)

    def selflink():
        f = Fx()
        o = f.order()
        ln = o["_links"]["self"]
        return ln == {"href": f"{P}/orders/{o['id']}", "method": "GET"} and o["_links"]["collection"]["href"] == f"{P}/orders"
    c.check("moi payload don hang co _links.self (href + method) va collection", 3, selflink)

    c.check("CREATED: link self, collection, update(PUT), delete(DELETE), pay, cancel; KHONG co ship", 4,
            lambda: (lambda f: f.rels(f.at_state("CREATED")) == {"self", "collection", "update", "delete", "pay", "cancel"})(Fx()))
    c.check("PAID: chi self, collection, ship, cancel (het pay / update / delete)", 4,
            lambda: (lambda f: f.rels(f.at_state("PAID")) == {"self", "collection", "ship", "cancel"})(Fx()))

    def terminal():
        f = Fx()
        return (f.rels(f.at_state("SHIPPED")) == {"self", "collection"}
                and f.rels(f.at_state("CANCELLED")) == {"self", "collection", "delete"})
    c.check("trang thai cuoi: SHIPPED chi con self/collection; CANCELLED chi them delete", 4, terminal)

    def followable():
        f = Fx()
        n = 0
        for state in ("CREATED", "PAID"):
            rels = f.rels(f.at_state(state))
            for rel in rels:
                oid = f.at_state(state)                        # moi link duoc theo tren mot don moi
                ln = f.req("GET", f"{P}/orders/{oid}", "alice").body["_links"][rel]
                n += 1
                body = ITEMS if ln["method"] == "PUT" else None
                r = f.req(ln["method"], ln["href"], "admin", body)
                if r.status not in (200, 204):
                    return False
        return n >= 10
    c.check("moi link trong _links di theo duoc that (dung method + href), khong ra 404/405/409", 3, followable)

    def matrix():
        f = Fx()
        legal = {("CREATED", "pay"): "PAID", ("CREATED", "cancel"): "CANCELLED", ("PAID", "ship"): "SHIPPED",
                 ("PAID", "cancel"): "CANCELLED"}
        ok = True
        for (state, action), new in legal.items():
            oid = f.at_state(state)
            r = f.req("POST", f"{P}/orders/{oid}/{action}", "admin")
            ok &= r.status == 200 and r.body["status"] == new
        for state in ("CREATED", "PAID", "SHIPPED", "CANCELLED"):
            for action in ("pay", "ship", "cancel"):
                if (state, action) in legal:
                    continue
                oid = f.at_state(state)
                r = f.req("POST", f"{P}/orders/{oid}/{action}", "admin")
                ok &= r.status == 409 and f.req("GET", f"{P}/orders/{oid}", "admin").body["status"] == state
        return ok
    c.check("ma tran chuyen trang thai day du: 4 hop le -> 200 dung trang thai moi; 8 khong hop le -> 409 va trang thai giu nguyen", 5, matrix)

    def listing():
        f = Fx()
        f.order()
        b = f.req("GET", f"{P}/orders", "alice").body
        return "_links" in b and all("_links" in i and "self" in i["_links"] for i in b["items"]) and "create" in b["_links"]
    c.check("danh sach co _links rieng (self, create) va moi phan tu co _links", 2, listing)


# ------------------------------------------------------------------ C. JWT filter & error handling (25)
def grade_jwt():
    c = Crit("JWT authentication filter & error handling", 25)

    def login_ok():
        f = Fx()
        r = f.api.handle("POST", f"{P}/auth/token", {}, b'{"username":"alice","password":"alice123"}')
        t = r.body["access_token"]
        parts = t.split(".")
        pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
        hdr, cl = json.loads(pad(parts[0])), json.loads(pad(parts[1]))
        sig = b64u(hmac.new(f.config.JWT_SECRET, f"{parts[0]}.{parts[1]}".encode(), hashlib.sha256).digest())
        return (r.status == 200 and len(parts) == 3 and hdr["alg"] == "HS256" and r.body["token_type"] == "Bearer"
                and cl["sub"] == "alice" and cl["role"] == "customer" and cl["exp"] > cl["iat"] and sig == parts[2]
                and r.body["expires_in"] == cl["exp"] - cl["iat"])
    c.check("POST /auth/token -> JWT HS256 chuan (3 phan, chu ky HMAC-SHA256 dung, claims sub/role/iat/exp, token_type Bearer)", 4, login_ok)

    def bad_login():
        f = Fx()
        rs = [f.api.handle("POST", f"{P}/auth/token", {}, json.dumps(b).encode()) for b in
              ({"username": "alice", "password": "nope"}, {"username": "ghost", "password": "x"},
               {"username": "alice"}, {"username": 1, "password": 2})]
        bad_json = f.api.handle("POST", f"{P}/auth/token", {}, b"{oops")
        return all(r.status == 401 for r in rs) and bad_json.status == 400 and "WWW-Authenticate" in rs[0].headers
    c.check("dang nhap sai mat khau / user la / thieu truong -> 401; JSON hong -> 400", 3, bad_login)

    def missing():
        f = Fx()
        res = []
        for h in ({}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer"}, {"Authorization": "Bearer garbage"},
                  {"Authorization": "Bearer a.b.c"}, {"Authorization": "bearer " + f.tok["alice"]}):
            r = f.api.handle("GET", f"{P}/orders", h, b"")
            res.append(r.status == 401 and "WWW-Authenticate" in r.headers)
        return all(res[:5])
    c.check("thieu header / sai scheme / token rac -> 401 kem WWW-Authenticate (khong crash 500)", 3, missing)

    def attacks():
        f = Fx()
        t = f.tok["alice"]
        h, p, s = t.split(".")
        forged_payload = b64u(json.dumps({"sub": "admin", "role": "admin", "iat": 0, "exp": f.now + 999}).encode())
        none_tok = f"{b64u(json.dumps({'alg': 'none', 'typ': 'JWT'}).encode())}.{forged_payload}."
        tamper = f"{h}.{forged_payload}.{s}"
        s_flip = f"{h}.{p}.{s[:-2]}{'AA' if not s.endswith('AA') else 'BB'}"
        res = [f.req("GET", f"{P}/orders", token=x).status for x in (none_tok, tamper, s_flip)]
        f.now += f.config.JWT_TTL_SECONDS + 1
        expired = f.req("GET", f"{P}/orders", "alice").status
        f.now -= f.config.JWT_TTL_SECONDS + 1
        before = f.req("GET", f"{P}/orders", "alice").status
        return res == [401, 401, 401] and expired == 401 and before == 200
    c.check("alg=none, sua payload (nang quyen admin), sua chu ky, token het han (dong ho gia) -> deu 401; token hop le van 200", 5, attacks)

    def other_secret():
        f = Fx()
        import jwt_utils
        t = jwt_utils.encode({"sub": "admin", "role": "admin", "exp": f.now + 999}, b"another-secret")
        no_exp = jwt_utils.encode({"sub": "alice", "role": "customer"}, f.config.JWT_SECRET)
        return f.req("GET", f"{P}/orders", token=t).status == 401 and f.req("GET", f"{P}/orders", token=no_exp).status == 401
    c.check("token ky bang bi mat khac / thieu claim exp -> 401", 2, other_secret)

    def rbac():
        f = Fx()
        oid = f.order()["id"]
        a = f.req("GET", f"{P}/orders/{oid}", "bob").status == 403
        b = f.req("PUT", f"{P}/orders/{oid}", "bob", ITEMS).status == 403
        d = f.req("DELETE", f"{P}/orders/{oid}", "bob").status == 403
        e = f.req("POST", f"{P}/orders/{oid}/pay", "bob").status == 403
        f.req("POST", f"{P}/orders/{oid}/pay", "alice")
        s1 = f.req("POST", f"{P}/orders/{oid}/ship", "alice").status == 403
        s2 = f.req("POST", f"{P}/orders/{oid}/ship", "admin").status == 200
        adm = f.req("GET", f"{P}/orders/{oid}", "admin").status == 200
        return all((a, b, d, e, s1, s2, adm)) and f.req("GET", f"{P}/orders/9999", "bob").status == 404
    c.check("phan quyen: khong phai chu don -> 403 (GET/PUT/DELETE/pay); khach ship -> 403; admin ship + xem moi don", 4, rbac)

    def all_protected():
        from app import ROUTES
        f = Fx()
        out = []
        for m, p, _h, auth in ROUTES:
            path = p.replace("{id}", "101")
            body = b'{"username":"alice","password":"alice123"}' if not auth else b"{}"
            r = f.api.handle(m, path, {}, body)
            out.append((r.status == 401) == auth)
        return all(out)
    c.check("moi route (tru /auth/token) deu yeu cau JWT: khong token -> 401; /auth/token cong khai", 2, all_protected)

    def vector():
        import jwt_utils
        t = jwt_utils.encode({"sub": "1234567890", "name": "John Doe", "iat": 1516239022}, b"your-256-bit-secret")
        return t == ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ."
                     "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c")
    c.check("HS256 khop vi du chuan jwt.io / RFC 7519 (header, payload, chu ky tung byte)", 2, vector)

    c.state = None


# ------------------------------------------------------------------ D. OpenAPI 3.0 contract (15)
def load_yaml(text: str):
    try:
        import yaml
    except ImportError:
        return None
    return yaml.safe_load(text)


def grade_openapi():
    c = Crit("OpenAPI 3.0 contract specification & documentation", 15)
    path = os.path.join(HERE, "openapi.yaml")
    box: dict = {}

    def parses():
        with open(path, encoding="utf-8") as f:
            text = f.read()
        spec = load_yaml(text)
        if spec is None:                                     # khong co PyYAML: so voi ban phat lai tu code
            import openapi_spec
            if text != openapi_spec.to_yaml(openapi_spec.build_spec()):
                return False
            spec = openapi_spec.build_spec()
            box["fallback"] = True
        box["spec"] = spec
        return isinstance(spec, dict) and bool(spec.get("paths"))
    c.check("openapi.yaml ton tai va doc duoc la YAML hop le (co cay paths)", 3, parses)

    def header():
        s = box["spec"]
        sec = s["components"]["securitySchemes"]
        bearer = [v for v in sec.values() if v.get("type") == "http" and v.get("scheme") == "bearer"]
        return (re.fullmatch(r"3\.0\.\d+", str(s["openapi"])) and s["info"]["title"] and s["info"]["version"]
                and s["servers"] and bearer and bearer[0].get("bearerFormat") == "JWT" and s.get("security"))
    c.check("openapi 3.0.x, info.title/version, servers, securityScheme http bearer (JWT) + security toan cuc", 2, header)

    def coverage():
        from app import ROUTES
        s = box["spec"]
        doc = {(m.upper(), p) for p, item in s["paths"].items() for m in item if m in
               ("get", "put", "post", "delete", "patch", "head", "options")}
        return doc == {(m, p) for m, p, _h, _a in ROUTES}
    c.check("tai lieu hoa DUNG 9 operation cua server (khong thieu, khong thua)", 3, coverage)

    def statuses():
        s = box["spec"]
        P_ = P

        def codes(path, m):
            return set(s["paths"][path][m]["responses"])
        need = [(f"{P_}/orders", "post", {"201", "400", "401"}), (f"{P_}/orders", "get", {"200", "401"}),
                (f"{P_}/orders/{{id}}", "get", {"200", "401", "403", "404"}),
                (f"{P_}/orders/{{id}}", "put", {"200", "400", "401", "403", "404", "409"}),
                (f"{P_}/orders/{{id}}", "delete", {"204", "401", "403", "404", "409"}),
                (f"{P_}/orders/{{id}}/pay", "post", {"200", "401", "403", "404", "409"}),
                (f"{P_}/orders/{{id}}/ship", "post", {"200", "403", "409"}),
                (f"{P_}/orders/{{id}}/cancel", "post", {"200", "404", "409"}),
                (f"{P_}/auth/token", "post", {"200", "400", "401"})]
        ids = [op["operationId"] for item in s["paths"].values() for op in item.values()]
        login_open = s["paths"][f"{P_}/auth/token"]["post"].get("security") == []
        return all(n <= codes(p, m) for p, m, n in need) and len(set(ids)) == len(ids) == 9 and login_open
    c.check("moi operation khai bao du ma trang thai thuc te (200/201/204/400/401/403/404/409); operationId duy nhat; login security: []", 3, statuses)

    def schemas():
        import openapi_spec
        s = box["spec"]
        sc = s["components"]["schemas"]
        order = sc["Order"]
        return (not openapi_spec.validate(s) and "_links" in order["properties"] and set(order["properties"]["status"]["enum"])
                == {"CREATED", "PAID", "SHIPPED", "CANCELLED"} and "Error" in sc and "Link" in sc)
    c.check("schema Order (co _links, enum trang thai), Error, Link; moi $ref phan giai duoc; path param khai bao du", 2, schemas)

    def docs():
        s = box["spec"]
        ops = [op for item in s["paths"].values() for op in item.values()]
        has_ex = any("example" in m for op in ops for m in (op.get("requestBody", {}).get("content", {}) or {}).values()) \
            and any("example" in m for op in ops for r in op["responses"].values() for m in (r.get("content") or {}).values())
        return all(op.get("summary") and op.get("tags") for op in ops) and has_ex and s["info"].get("description")
    c.check("moi operation co summary + tags; co example cho request/response; info.description", 1, docs)

    def regen():
        out = os.path.join(tempfile.mkdtemp(prefix="lab11g_"), "o.yaml")
        p = subprocess.run([sys.executable, os.path.join(HERE, "main.py"), "--export-spec", out],
                           cwd=HERE, capture_output=True, text=True, timeout=30)
        with open(out, encoding="utf-8") as a, open(path, encoding="utf-8") as b:
            return p.returncode == 0 and a.read() == b.read()
    c.check("main.py --export-spec tai tao dung file openapi.yaml da nop (deterministic)", 1, regen)


def main() -> int:
    t0 = time.time()
    for fn, nm, mx in ((grade_rest, "RESTful resource design & HTTP verb semantics", 35),
                       (grade_hateoas, "HATEOAS hypermedia links & state transitions", 25),
                       (grade_jwt, "JWT authentication filter & error handling", 25),
                       (grade_openapi, "OpenAPI 3.0 contract specification & documentation", 15)):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {nm} :: bo cham gap loi: {type(e).__name__}: {e}", flush=True)
            if not any(x.name == nm for x in CRITERIA):
                Crit(nm, mx)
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
