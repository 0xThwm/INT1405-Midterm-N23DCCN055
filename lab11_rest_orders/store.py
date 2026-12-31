"""Mô hình Order + máy trạng thái (CREATED -> PAID -> SHIPPED, CANCELLED) + kho in-memory."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

CREATED, PAID, SHIPPED, CANCELLED = "CREATED", "PAID", "SHIPPED", "CANCELLED"

# hành động -> (trạng thái hợp lệ, trạng thái mới)
TRANSITIONS = {
    "pay": ({CREATED}, PAID),
    "ship": ({PAID}, SHIPPED),
    "cancel": ({CREATED, PAID}, CANCELLED),
}
EDITABLE = {CREATED}                      # PUT chỉ khi chưa thanh toán
DELETABLE = {CREATED, CANCELLED}          # không xóa đơn đã trả tiền / đang giao


class Conflict(Exception):
    """Thao tác không hợp lệ ở trạng thái hiện tại -> HTTP 409."""


@dataclass
class Order:
    id: int
    owner: str
    items: list
    status: str = CREATED
    history: list = field(default_factory=list)

    @property
    def total(self) -> float:
        return round(sum(i["qty"] * i["price"] for i in self.items), 2)


class OrderStore:
    def __init__(self, first_id: int = 101):
        self._lock = threading.Lock()
        self._next = first_id
        self._orders: dict[int, Order] = {}

    def create(self, owner: str, items: list) -> Order:
        with self._lock:
            o = Order(self._next, owner, items, history=[CREATED])
            self._orders[o.id] = o
            self._next += 1
            return o

    def get(self, oid: int) -> Order | None:
        return self._orders.get(oid)

    def all(self) -> list[Order]:
        return sorted(self._orders.values(), key=lambda o: o.id)

    def replace_items(self, o: Order, items: list) -> None:
        with self._lock:
            if o.status not in EDITABLE:
                raise Conflict(f"Cannot update {o.status.lower()} order")
            o.items = items

    def transition(self, o: Order, action: str) -> Order:
        allowed, new = TRANSITIONS[action]
        with self._lock:
            if o.status not in allowed:
                raise Conflict(f"Cannot {action} order in state {o.status}")
            o.status = new
            o.history.append(new)
            return o

    def delete(self, o: Order) -> None:
        with self._lock:
            if o.status not in DELETABLE:
                raise Conflict(f"Cannot delete {o.status.lower()} order")
            del self._orders[o.id]
