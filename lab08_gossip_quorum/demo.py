"""Demo 5 process + kiểm tra chịu lỗi."""

from __future__ import annotations

import multiprocessing as mp
import time
from typing import Dict

from client import QuorumClient, QuorumError
from config import N_NODES
from node import run_replica
from store import validate_quorum


# --------------------------------------------------------------------------- #
# Demo
# --------------------------------------------------------------------------- #
def _versions(client: QuorumClient, key: str, nodes=range(1, N_NODES + 1)) -> Dict[int, int]:
    out = {}
    for i in nodes:
        d = client.dump(i)
        if d is not None:
            out[i] = d.get(key, {}).get("version", 0)
    return out


def _wait(pred, timeout: float, step: float = 0.25) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()


def demo(base_port: int, interval: float) -> int:
    procs: Dict[int, mp.Process] = {}
    for i in range(1, N_NODES + 1):
        p = mp.Process(target=run_replica, args=(i, base_port, interval, False), daemon=True)
        p.start()
        procs[i] = p
    c = QuorumClient(base_port=base_port)
    if not _wait(lambda: all(c.dump(i) is not None for i in range(1, N_NODES + 1)), 10):
        print("Không khởi động được 5 replica (kiểm tra cổng bị chiếm).")
        return 1

    try:
        print("=" * 70)
        print("Cấu hình Gifford: N=5, NR=3, NW=3  (3+3>5 ✓, 3>2.5 ✓)")
        print("=" * 70)
        validate_quorum(5, 3, 3)
        try:
            validate_quorum(5, 2, 3)
        except ValueError as e:
            print(f"[SYSTEM] Cấu hình NR=2,NW=3 bị từ chối: {e}")

        # 1) ghi vào quorum {S1,S2,S3}
        c.write("user1", "Bob", nw=3, nr=3, prefer=[1, 2, 3])
        v = _versions(c, "user1")
        stale = [f"S{i}" for i, x in v.items() if x == 0]
        print(f"[SYSTEM] Write Committed. {' and '.join(stale)} are stale (Ver 0).")

        # 2) đọc quorum chọn tệ nhất {S3,S4,S5}: vẫn thấy Bob vì giao nhau tại S3
        c.read("user1", nr=3, nw=3, prefer=[3, 4, 5])

        # 3) chờ gossip lan tới S4,S5
        ok = _wait(lambda: all(x == 1 for x in _versions(c, "user1").values()), 40)
        print(f"[SYSTEM] Gossip convergence (Ver 1 trên cả 5 node): {'OK' if ok else 'TIMEOUT'}")

        # 4) xóa bằng tombstone, ghi vào {S1,S2,S3}; S4,S5 chưa biết
        c.delete("user1", nw=3, nr=3, prefer=[1, 2, 3])
        c.read("user1", nr=3, nw=3, prefer=[3, 4, 5])     # phải trả NOT FOUND
        ok = _wait(lambda: all(x == 2 for x in _versions(c, "user1").values()), 40)
        snaps = [c.dump(i) for i in range(1, N_NODES + 1)]
        same = all(s == snaps[0] for s in snaps) and snaps[0]["user1"]["is_tombstone"]
        if ok and same:
            print("[SYSTEM] All nodes successfully converged via Tombstone gossip.")
        else:
            print("[SYSTEM] Chưa hội tụ trong thời gian chờ.")
            return 1

        # 5) Chịu lỗi: N-NW = 2 node chết vẫn ghi được; 3 node chết thì không
        print("\n" + "=" * 70)
        print("Chịu lỗi (Write tolerance = N - NW = 2)")
        print("=" * 70)
        for i in (4, 5):
            procs[i].terminate(); procs[i].join()
            print(f"[SYSTEM] Crash S{i}")
        c.write("user2", "Carol", nw=3, nr=3)
        print("[SYSTEM] Write vẫn thành công với 2 node chết.")
        procs[3].terminate(); procs[3].join()
        print("[SYSTEM] Crash S3")
        try:
            c.write("user2", "Dave", nw=3, nr=3)
            print("[SYSTEM] BUG: write không được phép thành công")
            return 1
        except QuorumError as e:
            print(f"[SYSTEM] Write bị từ chối đúng như lý thuyết: {e}")
        return 0
    finally:
        for p in procs.values():
            if p.is_alive():
                p.terminate()
