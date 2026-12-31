from __future__ import annotations

import multiprocessing as mp
import time
from typing import Dict, Optional

import transport
from config import BASE_PORT, HEARTBEAT_S, N_NODES
from node import port_of, run_node


def leaders(base: int, pids) -> Dict[int, Optional[int]]:
    out = {}
    for p in pids:
        r = transport.rpc(port_of(p, base), {"op": "STATUS"}, timeout=0.5)
        out[p] = r["leader"] if r else None
    return out


# Demo cố định P2 là tiến trình phát hiện lỗi đầu tiên (các node khác ping rất thưa) để trace luôn có đủ
# ELECTION -> OK -> COORDINATOR. Khi chạy tay (--node k) mọi tiến trình đều ping mỗi HEARTBEAT_S giây.
DETECTOR = 2


def demo(base_port: int = BASE_PORT, timeout: float = 20.0) -> int:
    procs = {p: mp.Process(target=run_node, args=(p, base_port, HEARTBEAT_S if p == DETECTOR else 60.0), daemon=True) for p in range(1, N_NODES + 1)}
    for pr in procs.values():
        pr.start()
    try:
        end = time.time() + 10
        while time.time() < end and None in leaders(base_port, procs).values():
            time.sleep(0.1)
        print(f"[SYSTEM] 5 tiến trình sẵn sàng, leader ban đầu: {leaders(base_port, procs)}")
        time.sleep(0.3)

        print(f"[SYSTEM] Active Leader P{N_NODES} terminated.")
        procs[N_NODES].terminate()
        procs[N_NODES].join()

        alive = [p for p in procs if p != N_NODES]
        end = time.time() + timeout
        while time.time() < end:
            seen = leaders(base_port, alive)
            if all(v == N_NODES - 1 for v in seen.values()):
                break
            time.sleep(0.2)
        seen = leaders(base_port, alive)
        ok = all(v == N_NODES - 1 for v in seen.values())
        print(f"[VERIFY] Leader mà mỗi tiến trình còn sống tin: {seen}")
        print("[VERIFY] " + (f"Đạt: tất cả đồng ý leader mới là P{N_NODES - 1}" if ok else "THẤT BẠI"))
        return int(not ok)
    finally:
        for pr in procs.values():
            if pr.is_alive():
                pr.terminate()
