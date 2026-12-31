"""Hằng số cấu hình."""

from __future__ import annotations


HOST = "127.0.0.1"


BASE_PORT = 7001


N_NODES = 5


GOSSIP_INTERVAL = 2.0          # theo đề: mỗi 2 giây


RPC_TIMEOUT = 1.0


def port_of(node_id: int, base: int = BASE_PORT) -> int:
    return base + node_id - 1  # node_id: 1..5
