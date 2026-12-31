"""Unit test Lab 11 (unittest, stdlib). Chạy: python3 main.py --test  hoặc  python3 -m unittest"""

from __future__ import annotations

import json
import unittest

import jwt_utils
import openapi_spec
import server
from app import ROUTES, Api
from demo import call

P = "/api/v1"
ITEMS = {"items": [{"sku": "BOOK-1", "qty": 2, "price": 9.5}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.now = 1_000_000.0
        self.logs: list = []
        self.api = Api(clock=lambda: self.now, log=self.logs.append)
        self.tok = {u: self.login(u, p) for u, p in (("alice", "alice123"), ("bob", "bob123"), ("admin", "admin123"))}

    def login(self, u, p):
        return self.api.handle("POST", f"{P}/auth/token", body=json.dumps({"username": u, "password": p}).encode()).body["access_token"]

    def req(self, method, path, user=None, body=None, token=None):
        h = {"Authorization": f"Bearer {token or self.tok[user]}"} if (user or token) else {}
        raw = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        return self.api.handle(method, path, h, raw)

    def new_order(self, user="alice"):
        return self.req("POST", f"{P}/orders", user, ITEMS).body


class Resources(Base):
    def test_create_and_get(self):
        r = self.req("POST", f"{P}/orders", "alice", ITEMS)
        self.assertEqual((r.status, r.headers["Location"], r.body["total"]), (201, f"{P}/orders/101", 19.0))
        self.assertEqual(self.req("GET", f"{P}/orders/101", "alice").status, 200)
        self.assertEqual(self.req("GET", f"{P}/orders/999", "alice").status, 404)

    def test_list_is_scoped_by_owner(self):
        self.new_order("alice")
        self.new_order("bob")
        self.assertEqual(self.req("GET", f"{P}/orders", "alice").body["count"], 1)
        self.assertEqual(self.req("GET", f"{P}/orders", "admin").body["count"], 2)

    def test_put_and_delete_rules(self):
        o = self.new_order()
        r = self.req("PUT", f"{P}/orders/{o['id']}", "alice", {"items": [{"sku": "X", "qty": 1, "price": 5}]})
        self.assertEqual((r.status, r.body["total"]), (200, 5))
        self.req("POST", f"{P}/orders/{o['id']}/pay", "alice")
        self.assertEqual(self.req("PUT", f"{P}/orders/{o['id']}", "alice", ITEMS).status, 409)
        r = self.req("DELETE", f"{P}/orders/{o['id']}", "alice")
        self.assertEqual((r.status, r.body["error"]["message"]), (409, "Cannot delete paid order"))

    def test_validation_400(self):
        for bad in ({}, {"items": []}, {"items": [{"sku": "a", "qty": 0, "price": 1}]},
                    {"items": [{"sku": "a", "qty": True, "price": 1}]}, {"items": [{"sku": " ", "qty": 1, "price": 1}]},
                    {"items": [{"sku": "a", "qty": 1, "price": -1}]}, [1], b"{oops"):
            self.assertEqual(self.req("POST", f"{P}/orders", "alice", bad).status, 400, bad)

    def test_405_has_allow(self):
        r = self.req("PATCH", f"{P}/orders", "alice")
        self.assertEqual(r.status, 405)
        self.assertIn("POST", r.headers["Allow"])


class Hateoas(Base):
    def rels(self, oid, user="alice"):
        return set(self.req("GET", f"{P}/orders/{oid}", user).body["_links"])

    def test_links_follow_state(self):
        oid = self.new_order()["id"]
        self.assertEqual(self.rels(oid), {"self", "collection", "update", "delete", "pay", "cancel"})
        self.req("POST", f"{P}/orders/{oid}/pay", "alice")
        self.assertEqual(self.rels(oid), {"self", "collection", "ship", "cancel"})
        self.req("POST", f"{P}/orders/{oid}/ship", "admin")
        self.assertEqual(self.rels(oid), {"self", "collection"})

    def test_cancelled_can_only_be_deleted(self):
        oid = self.new_order()["id"]
        self.req("POST", f"{P}/orders/{oid}/cancel", "alice")
        self.assertEqual(self.rels(oid), {"self", "collection", "delete"})
        self.assertEqual(self.req("POST", f"{P}/orders/{oid}/pay", "alice").status, 409)


class Auth(Base):
    def test_missing_and_bad_tokens(self):
        self.assertEqual(self.req("GET", f"{P}/orders").status, 401)
        self.assertIn("WWW-Authenticate", self.req("GET", f"{P}/orders").headers)
        self.assertEqual(self.req("GET", f"{P}/orders", token="a.b.c").status, 401)
        t = self.tok["alice"]
        self.assertEqual(self.req("GET", f"{P}/orders", token=t[:-3] + "AAA").status, 401)

    def test_expired_token(self):
        self.now += 3601
        self.assertEqual(self.req("GET", f"{P}/orders", "alice").status, 401)

    def test_alg_none_rejected(self):
        b = lambda d: jwt_utils._b64e(json.dumps(d).encode())  # noqa: E731
        tok = f"{b({'alg': 'none'})}.{b({'sub': 'admin', 'role': 'admin', 'exp': self.now + 99})}."
        self.assertEqual(self.req("GET", f"{P}/orders", token=tok).status, 401)

    def test_roles(self):
        oid = self.new_order()["id"]
        self.assertEqual(self.req("GET", f"{P}/orders/{oid}", "bob").status, 403)
        self.assertEqual(self.req("GET", f"{P}/orders/{oid}", "admin").status, 200)
        self.req("POST", f"{P}/orders/{oid}/pay", "alice")
        self.assertEqual(self.req("POST", f"{P}/orders/{oid}/ship", "alice").status, 403)

    def test_bad_login(self):
        r = self.api.handle("POST", f"{P}/auth/token", {}, b'{"username":"alice","password":"x"}')
        self.assertEqual(r.status, 401)

    def test_jwt_known_vector(self):
        tok = jwt_utils.encode({"sub": "1234567890", "name": "John Doe", "iat": 1516239022}, b"your-256-bit-secret")
        self.assertTrue(tok.endswith("SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"))


class Trace(Base):
    def test_sample_lines(self):
        oid = self.new_order()["id"]
        self.req("GET", f"{P}/orders/{oid}", "alice")
        self.req("POST", f"{P}/orders/{oid}/pay", "alice")
        self.req("DELETE", f"{P}/orders/{oid}", "alice")
        text = "\n".join(self.logs)
        for s in (f"[HTTP GET {P}/orders/{oid}] -> 200 OK | Payload + HATEOAS _links returned.",
                  f"[HTTP POST {P}/orders/{oid}/pay] -> 200 OK | JWT Validated | State Updated to PAID.",
                  f"[HTTP DELETE {P}/orders/{oid}] -> 409 Conflict | Cannot delete paid order"):
            self.assertIn(s, text)


class OpenAPI(unittest.TestCase):
    def test_spec_valid_and_complete(self):
        spec = openapi_spec.build_spec()
        self.assertEqual(openapi_spec.validate(spec), [])
        documented = {(m.upper(), p) for p, item in spec["paths"].items() for m in item}
        self.assertEqual(documented, {(m, p) for m, p, _h, _a in ROUTES})

    def test_yaml_roundtrip(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML không có")
        spec = openapi_spec.build_spec()
        self.assertEqual(yaml.safe_load(openapi_spec.to_yaml(spec)), spec)


class Http(unittest.TestCase):
    def test_real_server(self):
        srv, _api, base = server.start(port=0)
        try:
            st, _, b = call(base, "POST", f"{P}/auth/token", body={"username": "alice", "password": "alice123"})
            tok = b["access_token"]
            st, h, o = call(base, "POST", f"{P}/orders", tok, ITEMS)
            self.assertEqual((st, h["Location"]), (201, f"{P}/orders/{o['id']}"))
            st, _, body = call(base, "DELETE", f"{P}/orders/{o['id']}", tok)
            self.assertEqual((st, body), (204, None))
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
