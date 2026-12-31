"""Demo Lab 05: 1 Coordinator + 3 Participant là 4 process; xung đột khóa, commit, crash + recovery."""
from __future__ import annotations

import multiprocessing as mp
import os
import shutil
import tempfile
import time
from typing import Dict

import transport
from config import COORD_PORT, N_PARTICIPANTS, PARTICIPANT_BASE, participant_port
from coordinator import run_coordinator
from participant import run_participant
from transport import log


def dump(pid: int, base: int):
    return transport.rpc(participant_port(pid, base), {"op": "DUMP"}, 1.0)


def wait_up(port: int, timeout: float = 10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if transport.rpc(port, {"op": "DUMP"}, 0.3) is not None or transport.rpc(port, {"op": "DECISION", "tx": -1}, 0.3):
            return True
        time.sleep(0.1)
    return False


def begin(base: int, tx: int, writes: Dict[int, list]) -> str:
    r = transport.rpc(base + 0, {"op": "BEGIN", "tx": tx, "writes": {str(p): kv for p, kv in writes.items()}}, 10.0)
    return r["outcome"]


def demo(base: int = PARTICIPANT_BASE, keep_dir: str | None = None) -> int:
    """keep_dir: thư mục giữ lại file WAL sau demo (deliverable); None = thư mục tạm, xóa khi xong."""
    wal_dir = keep_dir or tempfile.mkdtemp(prefix="lab05_wal_")
    os.makedirs(wal_dir, exist_ok=True)
    for name in ["coord.wal"] + [f"p{p}.wal" for p in range(1, N_PARTICIPANTS + 1)]:
        if os.path.exists(os.path.join(wal_dir, name)):
            os.remove(os.path.join(wal_dir, name))            # demo luôn bắt đầu từ log rỗng
    wal = lambda name: os.path.join(wal_dir, name)
    procs = {"C": mp.Process(target=run_coordinator, args=(wal("coord.wal"), base, base), daemon=True)}
    for p in range(1, N_PARTICIPANTS + 1):
        procs[p] = mp.Process(target=run_participant, args=(p, wal(f"p{p}.wal"), base, base), daemon=True)
    for pr in procs.values():
        pr.start()
    rc = 0
    try:
        for port in [base] + [participant_port(p, base) for p in range(1, N_PARTICIPANTS + 1)]:
            if not wait_up(port):
                print("Không khởi động được tiến trình (kiểm tra cổng).")
                return 1
        print(f"[SYSTEM] 1 Coordinator (cổng {base}) + 3 Participant; WAL tại {wal_dir}\n")

        print("=== Kịch bản 1: Participant P3 vote ABORT (xung đột khóa) ===")
        transport.rpc(participant_port(3, base), {"op": "HOLD_LOCK", "key": "x"})
        out = begin(base, 101, {1: ["x", 10], 2: ["x", 20], 3: ["x", 30]})
        ok = out == "ABORT" and all(dump(p, base)["store"] == {} for p in (1, 2, 3))
        print(f"[SYSTEM] Tx 101 {'Aborted Cleanly.' if ok else 'LỖI'}")
        rc |= not ok

        print("\n=== Kịch bản 2: tất cả vote COMMIT ===")
        out = begin(base, 102, {1: ["y", 1], 2: ["y", 2], 3: ["y", 3]})
        ok = out == "COMMIT" and [dump(p, base)["store"] for p in (1, 2, 3)] == [{"y": 1}, {"y": 2}, {"y": 3}]
        print(f"[SYSTEM] Tx 102 {'Committed on all participants.' if ok else 'LỖI'}")
        rc |= not ok

        print("\n=== Kịch bản 3: P2 crash sau khi vote COMMIT, rồi reboot + recovery từ WAL ===")
        transport.rpc(participant_port(2, base), {"op": "ARM_CRASH"})
        out = begin(base, 103, {1: ["z", 7], 2: ["z", 8], 3: ["z", 9]})
        procs[2].join(timeout=3)
        print(f"[SYSTEM] Tx 103 quyết định {out}; P2 đã chết (alive={procs[2].is_alive()})")
        print("[SYSTEM] Reboot P2 ...")
        procs[2] = mp.Process(target=run_participant, args=(2, wal("p2.wal"), base, base), daemon=True)
        procs[2].start()
        end = time.time() + 10
        d = None
        while time.time() < end:
            d = dump(2, base)
            if d and d["store"].get("z") == 8:
                break
            time.sleep(0.2)
        ok = out == "COMMIT" and d and d["store"] == {"y": 2, "z": 8} and d["locks"] == {}
        print(f"[SYSTEM] P2 sau recovery: store={d['store'] if d else None} -> {'đạt (tx 103 đã commit, khóa đã nhả)' if ok else 'LỖI'}")
        rc |= not ok
    finally:
        for pr in procs.values():
            if pr.is_alive():
                pr.terminate()
        if keep_dir is None:
            shutil.rmtree(wal_dir, ignore_errors=True)
    return int(rc)
