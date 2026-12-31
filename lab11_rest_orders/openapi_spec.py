"""Sinh đặc tả OpenAPI 3.0.3 (YAML) từ bảng ROUTES của app.py + bộ kiểm tra cấu trúc.

Không cần thư viện ngoài: có sẵn bộ phát YAML nhỏ (đủ cho cây dict/list/str/int/float/bool/None).
Chạy:  python3 openapi_spec.py [đường_dẫn]   (mặc định ghi openapi.yaml cạnh file này)
"""

from __future__ import annotations

import json
import os
import re
import sys

import config
from app import ROUTES

HERE = os.path.dirname(os.path.abspath(__file__))
STATES = ["CREATED", "PAID", "SHIPPED", "CANCELLED"]


def _ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def _json(schema: dict, example=None) -> dict:
    media = {"schema": schema}
    if example is not None:
        media["example"] = example
    return {"application/json": media}


def _err(desc: str, example_msg: str) -> dict:
    return {"description": desc,
            "content": _json(_ref("Error"), {"error": {"status": 0, "message": example_msg}})}


def _order_example(status="CREATED", links=None) -> dict:
    return {"id": 102, "owner": "alice", "status": status,
            "items": [{"sku": "BOOK-1", "qty": 2, "price": 9.5}], "total": 19.0,
            "_links": links or {
                "self": {"href": f"{config.API_PREFIX}/orders/102", "method": "GET"},
                "collection": {"href": f"{config.API_PREFIX}/orders", "method": "GET"},
                "update": {"href": f"{config.API_PREFIX}/orders/102", "method": "PUT"},
                "delete": {"href": f"{config.API_PREFIX}/orders/102", "method": "DELETE"},
                "pay": {"href": f"{config.API_PREFIX}/orders/102/pay", "method": "POST"},
                "cancel": {"href": f"{config.API_PREFIX}/orders/102/cancel", "method": "POST"}}}


E401 = _err("Thiếu / sai / hết hạn JWT (kèm header WWW-Authenticate)", "Invalid token: token đã hết hạn")
E403 = _err("Không đủ quyền (không phải chủ đơn hoặc không phải admin)", "You do not own this order")
E404 = _err("Không có đơn hàng này", "Order 999 not found")
E400 = _err("Dữ liệu gửi lên không hợp lệ", "Validation failed")


def _conflict(msg: str) -> dict:
    return _err("Thao tác không hợp lệ với trạng thái hiện tại của đơn hàng", msg)


ID_PARAM = {"name": "id", "in": "path", "required": True, "description": "Mã đơn hàng",
            "schema": {"type": "integer", "minimum": 1}, "example": 102}

# handler -> thông tin tài liệu của operation
DOCS = {
    "login": {
        "tag": "auth", "summary": "Đăng nhập, nhận JWT (HS256)", "public": True,
        "description": "Đổi username/password lấy Bearer token. Token hết hạn sau `expires_in` giây.",
        "request": ("TokenRequest", {"username": "alice", "password": "alice123"}),
        "responses": {"200": {"description": "Cấp token", "content": _json(_ref("TokenResponse"))},
                      "400": E400, "401": _err("Sai thông tin đăng nhập", "Bad credentials")}},
    "list_orders": {
        "tag": "orders", "summary": "Liệt kê đơn hàng (khách: của mình; admin: tất cả)",
        "responses": {"200": {"description": "Danh sách kèm `_links`", "content": _json(_ref("OrderList"))},
                      "401": E401}},
    "create_order": {
        "tag": "orders", "summary": "Tạo đơn hàng mới (trạng thái CREATED)",
        "request": ("OrderInput", {"items": [{"sku": "BOOK-1", "qty": 2, "price": 9.5}]}),
        "responses": {"201": {"description": "Đã tạo", "headers": {"Location": {
            "description": "URI của đơn mới", "schema": {"type": "string"}}},
            "content": _json(_ref("Order"), _order_example())},
            "400": E400, "401": E401}},
    "get_order": {
        "tag": "orders", "summary": "Xem một đơn hàng (kèm HATEOAS `_links`)",
        "responses": {"200": {"description": "Đơn hàng + liên kết chuyển trạng thái hợp lệ",
                              "content": _json(_ref("Order"), _order_example())},
                      "401": E401, "403": E403, "404": E404}},
    "update_order": {
        "tag": "orders", "summary": "Thay toàn bộ danh sách hàng (idempotent; chỉ khi CREATED)",
        "request": ("OrderInput", {"items": [{"sku": "BOOK-2", "qty": 1, "price": 15}]}),
        "responses": {"200": {"description": "Đã thay", "content": _json(_ref("Order"))},
                      "400": E400, "401": E401, "403": E403, "404": E404,
                      "409": _conflict("Cannot update paid order")}},
    "delete_order": {
        "tag": "orders", "summary": "Xóa đơn hàng (idempotent; chỉ CREATED hoặc CANCELLED)",
        "responses": {"204": {"description": "Đã xóa, không có body"}, "401": E401, "403": E403, "404": E404,
                      "409": _conflict("Cannot delete paid order")}},
    "pay_order": {
        "tag": "transitions", "summary": "Thanh toán: CREATED -> PAID",
        "responses": {"200": {"description": "Đã chuyển sang PAID", "content": _json(_ref("Order"))},
                      "401": E401, "403": E403, "404": E404,
                      "409": _conflict("Cannot pay order in state PAID")}},
    "ship_order": {
        "tag": "transitions", "summary": "Giao hàng: PAID -> SHIPPED (chỉ admin)",
        "responses": {"200": {"description": "Đã chuyển sang SHIPPED", "content": _json(_ref("Order"))},
                      "401": E401, "403": _err("Chỉ admin được giao hàng", "Only admin can ship orders"),
                      "404": E404, "409": _conflict("Cannot ship order in state CREATED")}},
    "cancel_order": {
        "tag": "transitions", "summary": "Hủy: CREATED hoặc PAID -> CANCELLED",
        "responses": {"200": {"description": "Đã chuyển sang CANCELLED", "content": _json(_ref("Order"))},
                      "401": E401, "403": E403, "404": E404,
                      "409": _conflict("Cannot cancel order in state SHIPPED")}},
}


def build_spec() -> dict:
    paths: dict = {}
    for method, path, handler, needs_auth in ROUTES:
        d = DOCS[handler]
        op: dict = {"operationId": handler, "tags": [d["tag"]], "summary": d["summary"]}
        if d.get("description"):
            op["description"] = d["description"]
        if "{id}" in path:
            op["parameters"] = [ID_PARAM]
        if d.get("request"):
            name, ex = d["request"]
            op["requestBody"] = {"required": True, "content": _json(_ref(name), ex)}
        if not needs_auth:
            op["security"] = []                                # endpoint công khai
        op["responses"] = d["responses"]
        paths.setdefault(path, {})[method.lower()] = op

    link = {"type": "object", "required": ["href", "method"], "properties": {
        "href": {"type": "string", "example": f"{config.API_PREFIX}/orders/102/pay"},
        "method": {"type": "string", "enum": ["GET", "POST", "PUT", "DELETE"]}}}
    item = {"type": "object", "required": ["sku", "qty", "price"], "properties": {
        "sku": {"type": "string", "minLength": 1}, "qty": {"type": "integer", "minimum": 1, "maximum": 1000000},
        "price": {"type": "number", "minimum": 0, "maximum": 1000000000}}}
    links = {"type": "object", "description": "HATEOAS: chỉ liệt kê hành động hợp lệ ở trạng thái hiện tại",
             "additionalProperties": _ref("Link")}
    return {
        "openapi": "3.0.3",
        "info": {"title": "Order Management Service", "version": "1.0.0",
                 "description": "REST Richardson Level 3: tài nguyên, HTTP verb, status code, JWT Bearer, HATEOAS.\n"
                                "Máy trạng thái: CREATED -> PAID -> SHIPPED; CANCELLED từ CREATED/PAID."},
        "servers": [{"url": f"http://{config.HOST}:{config.PORT}", "description": "Máy chủ lab"}],
        "tags": [{"name": "auth", "description": "Cấp JWT"},
                 {"name": "orders", "description": "CRUD đơn hàng"},
                 {"name": "transitions", "description": "Chuyển trạng thái (pay / ship / cancel)"}],
        "security": [{"bearerAuth": []}],
        "paths": paths,
        "components": {
            "securitySchemes": {"bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}},
            "schemas": {
                "Link": link, "OrderItem": item,
                "Order": {"type": "object", "required": ["id", "owner", "status", "items", "total", "_links"],
                          "properties": {"id": {"type": "integer"}, "owner": {"type": "string"},
                                         "status": {"type": "string", "enum": STATES},
                                         "items": {"type": "array", "items": _ref("OrderItem")},
                                         "total": {"type": "number"}, "_links": links}},
                "OrderInput": {"type": "object", "required": ["items"], "properties": {
                    "items": {"type": "array", "minItems": 1, "items": _ref("OrderItem")}}},
                "OrderList": {"type": "object", "required": ["count", "items"], "properties": {
                    "count": {"type": "integer"}, "items": {"type": "array", "items": _ref("Order")},
                    "_links": links}},
                "TokenRequest": {"type": "object", "required": ["username", "password"], "properties": {
                    "username": {"type": "string"}, "password": {"type": "string", "format": "password"}}},
                "TokenResponse": {"type": "object", "required": ["access_token", "token_type", "expires_in"],
                                  "properties": {"access_token": {"type": "string"},
                                                 "token_type": {"type": "string", "enum": ["Bearer"]},
                                                 "expires_in": {"type": "integer"}}},
                "Error": {"type": "object", "required": ["error"], "properties": {"error": {
                    "type": "object", "required": ["status", "message"], "properties": {
                        "status": {"type": "integer"}, "message": {"type": "string"},
                        "details": {"type": "array", "items": {"type": "string"}}}}}},
            }},
    }


# ---------------------------------------------------------------------- YAML emitter
_SIMPLE_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _scalar(v) -> str:
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return json.dumps(str(v), ensure_ascii=False)             # chuỗi JSON = chuỗi YAML "..." hợp lệ


def _key(k) -> str:
    k = str(k)
    return k if _SIMPLE_KEY.match(k) else json.dumps(k, ensure_ascii=False)


def _emit(obj, indent: int) -> list:
    pad = " " * indent
    out: list = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict) and v:
                out.append(f"{pad}{_key(k)}:")
                out += _emit(v, indent + 2)
            elif isinstance(v, list) and v:
                out.append(f"{pad}{_key(k)}:")
                out += _emit(v, indent + 2)
            else:
                lit = "{}" if isinstance(v, dict) else "[]" if isinstance(v, list) else _scalar(v)
                out.append(f"{pad}{_key(k)}: {lit}")
    else:
        for v in obj:
            if isinstance(v, (dict, list)) and v:
                sub = _emit(v, indent + 2)
                sub[0] = pad + "- " + sub[0][indent + 2:]
                out += sub
            else:
                lit = "{}" if isinstance(v, dict) else "[]" if isinstance(v, list) else _scalar(v)
                out.append(f"{pad}- {lit}")
    return out


def to_yaml(obj) -> str:
    return "\n".join(_emit(obj, 0)) + "\n"


# ---------------------------------------------------------------------- kiểm tra cấu trúc
def validate(spec: dict) -> list:
    """Kiểm tra các ràng buộc chính của OpenAPI 3.0 (không thay thế validator đầy đủ). Trả danh sách lỗi."""
    errs: list = []
    if not str(spec.get("openapi", "")).startswith("3.0"):
        errs.append("openapi phải là 3.0.x")
    info = spec.get("info") or {}
    if not info.get("title") or not info.get("version"):
        errs.append("info.title/info.version bắt buộc")
    paths = spec.get("paths") or {}
    if not paths:
        errs.append("paths rỗng")
    schemas = (spec.get("components") or {}).get("schemas") or {}
    schemes = (spec.get("components") or {}).get("securitySchemes") or {}
    op_ids: set = set()

    def check_refs(node, where):
        if isinstance(node, dict):
            r = node.get("$ref")
            if r is not None and (not r.startswith("#/components/schemas/") or r.split("/")[-1] not in schemas):
                errs.append(f"{where}: $ref không phân giải được: {r}")
            for k, v in node.items():
                check_refs(v, where)
        elif isinstance(node, list):
            for v in node:
                check_refs(v, where)

    for path, item in paths.items():
        if not path.startswith("/"):
            errs.append(f"path {path} phải bắt đầu bằng /")
        declared = set(re.findall(r"\{([^}]+)\}", path))
        for method, op in item.items():
            where = f"{method.upper()} {path}"
            if method not in {"get", "put", "post", "delete", "options", "head", "patch", "trace"}:
                errs.append(f"{where}: method không hợp lệ")
                continue
            if not op.get("responses"):
                errs.append(f"{where}: thiếu responses")
            oid = op.get("operationId")
            if oid in op_ids:
                errs.append(f"{where}: operationId trùng {oid}")
            op_ids.add(oid)
            params = {p["name"] for p in op.get("parameters", []) if p.get("in") == "path"}
            if params != declared:
                errs.append(f"{where}: tham số path {declared} chưa khai báo đủ ({params})")
            for p in op.get("parameters", []):
                if p.get("in") == "path" and p.get("required") is not True:
                    errs.append(f"{where}: path param phải required: true")
            for code in op.get("responses", {}):
                if not (code == "default" or re.fullmatch(r"[1-5][0-9][0-9]", code)):
                    errs.append(f"{where}: mã trạng thái không hợp lệ {code!r}")
            for sec in (op.get("security") or []) + (spec.get("security") or []):
                for name in sec:
                    if name not in schemes:
                        errs.append(f"{where}: security scheme '{name}' chưa định nghĩa")
            check_refs(op, where)
    check_refs(schemas, "components.schemas")
    return errs


def export(path: str | None = None) -> str:
    path = path or os.path.join(HERE, "openapi.yaml")
    spec = build_spec()
    problems = validate(spec)
    if problems:
        raise ValueError("Đặc tả không hợp lệ: " + "; ".join(problems))
    with open(path, "w", encoding="utf-8") as f:
        f.write(to_yaml(spec))
    return path


if __name__ == "__main__":
    out = export(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"[OPENAPI] Đã ghi {out} (OpenAPI 3.0.3, {sum(len(v) for v in build_spec()['paths'].values())} operations).")
