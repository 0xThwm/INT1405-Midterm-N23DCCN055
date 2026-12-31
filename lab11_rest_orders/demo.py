"""Kịch bản demo đầy đủ: client HTTP thật (urllib) gọi server thật, đi theo HATEOAS _links."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import server

PFX = "/api/v1"


def call(base: str, method: str, path: str, token: str | None = None, body=None, raw: bytes | None = None):
    """Trả (status, headers, json|None)."""
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            payload = r.read()
            return r.status, dict(r.headers), (json.loads(payload) if payload else None)
    except urllib.error.HTTPError as e:
        payload = e.read()
        return e.code, dict(e.headers), (json.loads(payload) if payload else None)


def login(base: str, user: str, pw: str) -> str:
    st, _, body = call(base, "POST", f"{PFX}/auth/token", body={"username": user, "password": pw})
    assert st == 200, (st, body)
    return body["access_token"]


def follow(base: str, token: str, order: dict, rel: str):
    """Đi theo liên kết HATEOAS thay vì tự ghép URL."""
    link = order["_links"][rel]
    return call(base, link["method"], link["href"], token)


def demo(port: int = 0) -> int:
    srv, api, base = server.start(port=port)
    rc = 0

    def verify(label: str, ok: bool) -> None:
        nonlocal rc
        print(f"[VERIFY] {label}: {'OK' if ok else 'FAIL'}")
        rc |= not ok

    try:
        alice, bob, admin = (login(base, u, p) for u, p in
                             (("alice", "alice123"), ("bob", "bob123"), ("admin", "admin123")))
        print("\n--- 1) Tạo đơn (101, 102) ---")
        st, h, o1 = call(base, "POST", f"{PFX}/orders", alice, {"items": [{"sku": "PEN", "qty": 3, "price": 1.5}]})
        verify("POST -> 201 + Location", st == 201 and h.get("Location") == f"{PFX}/orders/101")
        st, h, o2 = call(base, "POST", f"{PFX}/orders", alice, {"items": [{"sku": "BOOK-1", "qty": 2, "price": 9.5}]})
        verify("đơn thứ hai có id 102, tổng 19.0", st == 201 and o2["id"] == 102 and o2["total"] == 19.0)

        print("\n--- 2) GET + HATEOAS ---")
        st, _, o = call(base, "GET", f"{PFX}/orders/102", alice)
        verify("CREATED: có link pay/cancel/update/delete, chưa có ship", st == 200
               and {"pay", "cancel", "update", "delete"} <= set(o["_links"]) and "ship" not in o["_links"])

        print("\n--- 3) Pay bằng cách đi theo _links ---")
        st, _, o = follow(base, alice, o, "pay")
        verify("PAID: link ship + cancel, không còn pay/update/delete",
               st == 200 and o["status"] == "PAID" and {"ship", "cancel"} <= set(o["_links"])
               and not ({"pay", "update", "delete"} & set(o["_links"])))

        print("\n--- 4) Ràng buộc trạng thái (409) ---")
        st, _, b = call(base, "DELETE", f"{PFX}/orders/102", alice)
        verify("DELETE đơn đã trả tiền -> 409 'Cannot delete paid order'",
               st == 409 and b["error"]["message"] == "Cannot delete paid order")
        st, _, _ = call(base, "POST", f"{PFX}/orders/102/pay", alice)
        verify("pay lần hai -> 409", st == 409)
        st, _, _ = call(base, "PUT", f"{PFX}/orders/102", alice, {"items": [{"sku": "X", "qty": 1, "price": 1}]})
        verify("PUT đơn đã trả tiền -> 409", st == 409)

        print("\n--- 5) Phân quyền (403) / JWT (401) ---")
        st, _, _ = call(base, "POST", f"{PFX}/orders/102/ship", alice)
        verify("khách không được ship -> 403", st == 403)
        st, _, _ = call(base, "GET", f"{PFX}/orders/102", bob)
        verify("bob xem đơn của alice -> 403", st == 403)
        st, h, _ = call(base, "GET", f"{PFX}/orders")
        verify("không có token -> 401 + WWW-Authenticate", st == 401 and "WWW-Authenticate" in h)
        st, _, _ = call(base, "GET", f"{PFX}/orders", alice[:-2] + "xx")
        verify("token bị sửa chữ ký -> 401", st == 401)

        print("\n--- 6) Admin ship, rồi hủy (409) ---")
        st, _, o = call(base, "GET", f"{PFX}/orders/102", admin)
        st, _, o = follow(base, admin, o, "ship")
        verify("admin ship -> SHIPPED, _links chỉ còn self/collection",
               st == 200 and o["status"] == "SHIPPED" and set(o["_links"]) == {"self", "collection"})
        st, _, _ = call(base, "POST", f"{PFX}/orders/102/cancel", alice)
        verify("cancel đơn đã giao -> 409", st == 409)

        print("\n--- 7) Validation (400) / 404 / 405 ---")
        st, _, b = call(base, "POST", f"{PFX}/orders", alice, {"items": [{"sku": "", "qty": 0, "price": -1}]})
        verify("dữ liệu sai -> 400 kèm danh sách lỗi", st == 400 and len(b["error"]["details"]) == 3)
        st, _, _ = call(base, "POST", f"{PFX}/orders", alice, raw=b"{not json")
        verify("JSON hỏng -> 400", st == 400)
        st, _, _ = call(base, "GET", f"{PFX}/orders/999", alice)
        verify("đơn không tồn tại -> 404", st == 404)
        st, h, _ = call(base, "PATCH", f"{PFX}/orders/102", alice, {})
        verify("PATCH không hỗ trợ -> 405 + Allow", st == 405 and "Allow" in h)

        print("\n--- 8) Hủy rồi xóa (idempotent) ---")
        st, _, o = call(base, "GET", f"{PFX}/orders/101", alice)
        st, _, o = follow(base, alice, o, "cancel")
        st1, _, _ = follow(base, alice, o, "delete")
        st2, _, _ = call(base, "DELETE", f"{PFX}/orders/101", alice)
        verify("CANCELLED -> DELETE 204; lần hai 404 (trạng thái cuối giống nhau)", (st1, st2) == (204, 404))
    finally:
        srv.shutdown()
        srv.server_close()
    return int(rc)
