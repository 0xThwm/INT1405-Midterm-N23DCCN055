"""Logic REST (không phụ thuộc framework): định tuyến, xác thực JWT, ánh xạ HTTP verb/status, HATEOAS."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, field

import config
import jwt_utils
from store import (CANCELLED, CREATED, DELETABLE, EDITABLE, PAID, SHIPPED,
                   TRANSITIONS, Conflict, Order, OrderStore)

P = config.API_PREFIX
MAX_QTY, MAX_PRICE = 1_000_000, 1_000_000_000     # chặn NaN/Infinity/số khổng lồ làm hỏng tổng tiền
REASONS = {200: "OK", 201: "Created", 204: "No Content", 400: "Bad Request", 401: "Unauthorized",
           403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed", 409: "Conflict"}

# Bảng route: (method, mẫu đường dẫn, tên handler, cần JWT). openapi_spec.py dùng lại bảng này.
ROUTES = [
    ("POST", f"{P}/auth/token", "login", False),
    ("GET", f"{P}/orders", "list_orders", True),
    ("POST", f"{P}/orders", "create_order", True),
    ("GET", f"{P}/orders/{{id}}", "get_order", True),
    ("PUT", f"{P}/orders/{{id}}", "update_order", True),
    ("DELETE", f"{P}/orders/{{id}}", "delete_order", True),
    ("POST", f"{P}/orders/{{id}}/pay", "pay_order", True),
    ("POST", f"{P}/orders/{{id}}/ship", "ship_order", True),
    ("POST", f"{P}/orders/{{id}}/cancel", "cancel_order", True),
]


@dataclass
class Response:
    status: int
    body: dict | None = None
    headers: dict = field(default_factory=dict)
    note: str = ""                                   # chú thích cho dòng log trace

    @property
    def reason(self) -> str:
        return REASONS.get(self.status, "")


class ApiError(Exception):
    def __init__(self, status: int, message: str, details: list | None = None, headers: dict | None = None):
        super().__init__(message)
        self.status, self.message, self.details, self.headers = status, message, details, headers or {}


def _compile(path: str):
    return re.compile("^" + re.sub(r"\{id\}", r"(\\d+)", path) + "$")


_COMPILED = [(m, _compile(p), h, auth) for m, p, h, auth in ROUTES]


class Api:
    def __init__(self, store: OrderStore | None = None, secret: bytes = config.JWT_SECRET,
                 clock=time.time, log=print):
        self.store = store or OrderStore(config.FIRST_ORDER_ID)
        self.secret, self.clock, self.log = secret, clock, log

    # ------------------------------------------------------------------ vào/ra
    def handle(self, method: str, path: str, headers: dict | None = None, body: bytes = b"") -> Response:
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        path = path.split("?", 1)[0].rstrip("/") or "/"
        try:
            resp = self._dispatch(method.upper(), path, headers, body)
        except ApiError as e:
            err = {"error": {"status": e.status, "message": e.message}}
            if e.details:
                err["error"]["details"] = e.details
            resp = Response(e.status, err, dict(e.headers), e.message)
        self.log(f"[HTTP {method.upper()} {path}] -> {resp.status} {resp.reason}"
                 + (f" | {resp.note}" if resp.note else ""))
        return resp

    def _dispatch(self, method, path, headers, body) -> Response:
        allowed = []
        for m, rx, handler, needs_auth in _COMPILED:
            match = rx.match(path)
            if not match:
                continue
            allowed.append(m)
            if m != method:
                continue
            claims = self._authenticate(headers) if needs_auth else None
            args = [int(g) for g in match.groups()]
            return getattr(self, handler)(claims, headers, body, *args)
        if allowed:
            raise ApiError(405, f"Method {method} not allowed", headers={"Allow": ", ".join(sorted(set(allowed)))})
        raise ApiError(404, f"No route for {path}")

    # ------------------------------------------------------------------ JWT filter
    def _authenticate(self, headers: dict) -> dict:
        auth = headers.get("authorization", "")
        challenge = {"WWW-Authenticate": 'Bearer realm="orders"'}
        if not auth.startswith("Bearer "):
            raise ApiError(401, "Missing or malformed Authorization header (expected Bearer token)", headers=challenge)
        try:
            return jwt_utils.decode(auth[7:].strip(), self.secret, self.clock())
        except jwt_utils.JWTError as e:
            raise ApiError(401, f"Invalid token: {e}",
                           headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from e

    # ------------------------------------------------------------------ tiện ích
    @staticmethod
    def _json(body: bytes) -> dict:
        try:
            data = json.loads(body.decode() or "null")
        except (ValueError, UnicodeDecodeError, RecursionError) as e:
            raise ApiError(400, "Body is not valid JSON") from e
        if not isinstance(data, dict):
            raise ApiError(400, "Body must be a JSON object")
        return data

    @staticmethod
    def _validate_items(data: dict) -> list:
        items, problems = data.get("items"), []
        if not isinstance(items, list) or not items:
            raise ApiError(400, "Validation failed", ["'items' must be a non-empty array"])
        clean = []
        for n, it in enumerate(items):
            if not isinstance(it, dict):
                problems.append(f"items[{n}] must be an object")
                continue
            sku, qty, price = it.get("sku"), it.get("qty"), it.get("price")
            if not isinstance(sku, str) or not sku.strip():
                problems.append(f"items[{n}].sku must be a non-empty string")
            if not isinstance(qty, int) or isinstance(qty, bool) or not 1 <= qty <= MAX_QTY:
                problems.append(f"items[{n}].qty must be an integer >= 1")
            if (not isinstance(price, (int, float)) or isinstance(price, bool) or not 0 <= price <= MAX_PRICE
                    or not math.isfinite(price)):
                problems.append(f"items[{n}].price must be a number >= 0")
            if not problems:
                clean.append({"sku": sku.strip(), "qty": qty, "price": price})
        if problems:
            raise ApiError(400, "Validation failed", problems)
        return clean

    def _load(self, claims: dict, oid: int) -> Order:
        o = self.store.get(oid)
        if o is None:
            raise ApiError(404, f"Order {oid} not found")
        if claims["role"] != "admin" and o.owner != claims["sub"]:
            raise ApiError(403, "You do not own this order")
        return o

    # ------------------------------------------------------------------ HATEOAS
    def links(self, o: Order) -> dict:
        base = f"{P}/orders/{o.id}"
        links = {"self": {"href": base, "method": "GET"}, "collection": {"href": f"{P}/orders", "method": "GET"}}
        if o.status in EDITABLE:
            links["update"] = {"href": base, "method": "PUT"}
        if o.status in DELETABLE:
            links["delete"] = {"href": base, "method": "DELETE"}
        for action, (valid, _new) in TRANSITIONS.items():
            if o.status in valid:
                links[action] = {"href": f"{base}/{action}", "method": "POST"}
        return links

    def view(self, o: Order) -> dict:
        return {"id": o.id, "owner": o.owner, "status": o.status, "items": o.items,
                "total": o.total, "_links": self.links(o)}

    # ------------------------------------------------------------------ handlers
    def login(self, _claims, _h, body, *_):
        data = self._json(body)
        user, pw = data.get("username"), data.get("password")
        rec = config.USERS.get(user) if isinstance(user, str) else None
        if rec is None or not isinstance(pw, str) or rec[0] != pw:
            raise ApiError(401, "Bad credentials", headers={"WWW-Authenticate": 'Bearer realm="orders"'})
        now = int(self.clock())
        token = jwt_utils.encode({"sub": user, "role": rec[1], "iat": now,
                                  "exp": now + config.JWT_TTL_SECONDS}, self.secret)
        return Response(200, {"access_token": token, "token_type": "Bearer",
                              "expires_in": config.JWT_TTL_SECONDS}, note=f"Token issued for {user} ({rec[1]})")

    def list_orders(self, claims, _h, _b):
        orders = [o for o in self.store.all() if claims["role"] == "admin" or o.owner == claims["sub"]]
        return Response(200, {"count": len(orders), "items": [self.view(o) for o in orders],
                              "_links": {"self": {"href": f"{P}/orders", "method": "GET"},
                                         "create": {"href": f"{P}/orders", "method": "POST"}}},
                        note=f"{len(orders)} orders returned.")

    def create_order(self, claims, _h, body):
        o = self.store.create(claims["sub"], self._validate_items(self._json(body)))
        return Response(201, self.view(o), {"Location": f"{P}/orders/{o.id}"},
                        note=f"Order {o.id} created | state CREATED.")

    def get_order(self, claims, _h, _b, oid):
        o = self._load(claims, oid)
        return Response(200, self.view(o), note="Payload + HATEOAS _links returned.")

    def update_order(self, claims, _h, body, oid):
        o = self._load(claims, oid)
        items = self._validate_items(self._json(body))
        try:
            self.store.replace_items(o, items)
        except Conflict as e:
            raise ApiError(409, str(e)) from e
        return Response(200, self.view(o), note="Order items replaced.")

    def delete_order(self, claims, _h, _b, oid):
        o = self._load(claims, oid)
        try:
            self.store.delete(o)
        except KeyError:                                 # request DELETE khác vừa xóa xong
            raise ApiError(404, f"Order {oid} not found") from None
        except Conflict as e:
            raise ApiError(409, str(e)) from e
        return Response(204, None, note="Order deleted.")

    def _transition(self, claims, oid, action):
        o = self._load(claims, oid)
        if action == "ship" and claims["role"] != "admin":
            raise ApiError(403, "Only admin can ship orders")
        try:
            self.store.transition(o, action)
        except Conflict as e:
            raise ApiError(409, str(e)) from e
        return Response(200, self.view(o), note=f"JWT Validated | State Updated to {o.status}.")

    def pay_order(self, claims, _h, _b, oid):
        return self._transition(claims, oid, "pay")

    def ship_order(self, claims, _h, _b, oid):
        return self._transition(claims, oid, "ship")

    def cancel_order(self, claims, _h, _b, oid):
        return self._transition(claims, oid, "cancel")
