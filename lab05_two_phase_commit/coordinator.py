"""Coordinator: chạy 2PC (START_2PC -> VOTE_REQUEST -> GLOBAL_COMMIT/ABORT) với WAL, phục hồi sau reboot."""
from __future__ import annotations

import threading
import time
from typing import Dict, List, Optional

import transport
from config import COORD_PORT, N_PARTICIPANTS, participant_port
from transport import log
from wal import WriteAheadLog


class Coordinator:
    def __init__(self, wal_path: str, n: int = N_PARTICIPANTS, port: int = COORD_PORT, base: int = 9600,
                 vote_timeout: float = 1.0, quiet: bool = False):
        self.wal, self.n, self.port, self.base = WriteAheadLog(wal_path), n, port, base
        self.vote_timeout, self.quiet = vote_timeout, quiet
        self.decisions: Dict[int, str] = {}           # tx -> "COMMIT" | "ABORT" (nạp lại từ WAL khi khởi động)
        self.running: set = set()                     # tx đang chạy, chưa có quyết định
        self.tx_lock = threading.Lock()               # chạy từng giao dịch một
        self.server = None

    def say(self, msg: str) -> None:
        if not self.quiet:
            log(f"[COORD] {msg}")

    def _call_all(self, msg_for: Dict[int, dict]) -> Dict[int, Optional[dict]]:
        """Multicast song song; None = timeout/không liên lạc được."""
        out: Dict[int, Optional[dict]] = {}

        def one(pid: int) -> None:
            out[pid] = transport.rpc(participant_port(pid, self.base), msg_for[pid], self.vote_timeout)
        threads = [threading.Thread(target=one, args=(p,)) for p in msg_for]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return out

    # -- 1 giao dịch 2PC ------------------------------------------------------------------------------------
    def execute(self, tx: int, writes: Dict[int, tuple]) -> str:
        """writes: {pid: (key, value)}. Trả về "COMMIT" hoặc "ABORT"."""
        with self.tx_lock:
            if tx in self.decisions:                                   # BEGIN lặp lại: idempotent, trả quyết định cũ
                return self.decisions[tx]
            self.say(f"Tx {tx} Started -> Log START_2PC")
            self.wal.append({"rec": "START_2PC", "tx": tx})            # WAL trước khi gửi
            self.running.add(tx)
            self.say(f"Tx {tx} state INIT -> WAIT")
            self.say("Multicast VOTE_REQUEST")
            replies = self._call_all({p: {"op": "VOTE_REQUEST", "tx": tx, "key": k, "value": v}
                                      for p, (k, v) in writes.items()})
            votes: Dict[int, str] = {}
            for p, r in replies.items():
                if r is None or "vote" not in r:             # không trả lời / trả lỗi: coi như ABORT
                    self.say(f"Timeout waiting for P{p} -> treat as VOTE_ABORT")
                    votes[p] = "VOTE_ABORT"
                else:
                    votes[p] = r["vote"]
                    if r["vote"] == "VOTE_ABORT":
                        self.say(f"Recv VOTE_ABORT from P{p}")
            commit = all(v == "VOTE_COMMIT" for v in votes.values())
            decision = "COMMIT" if commit else "ABORT"
            self.wal.append({"rec": f"GLOBAL_{decision}", "tx": tx})    # ghi quyết định rồi mới multicast
            self.decisions[tx] = decision
            self.running.discard(tx)
            self.say(f"Tx {tx} state WAIT -> {decision}")
            self.say(f"{'All VOTE_COMMIT' if commit else 'Recv VOTE_ABORT'} -> Log GLOBAL_{decision}")
            self._multicast_decision(tx, decision, list(writes))
            return decision

    def _multicast_decision(self, tx: int, decision: str, pids: List[int]) -> None:
        self.say(f"Multicast GLOBAL_{decision}")
        acks = self._call_all({p: {"op": f"GLOBAL_{decision}", "tx": tx} for p in pids})
        for p, r in acks.items():
            if r is None:
                self.say(f"P{p} không phản hồi -> sẽ tự hỏi lại (DECISION) khi hồi phục")

    # -- thông điệp tới Coordinator -------------------------------------------------------------------
    def handle(self, req: dict) -> dict:
        op = req.get("op")
        if op == "BEGIN":                                              # client yêu cầu chạy 1 giao dịch
            writes = {int(p): (kv[0], kv[1]) for p, kv in req["writes"].items()}
            return {"ok": True, "outcome": self.execute(int(req["tx"]), writes)}
        if op == "DECISION":                                           # participant in-doubt hỏi quyết định
            tx = int(req["tx"])
            if tx in self.decisions:
                return {"ok": True, "decision": self.decisions[tx]}
            if tx in self.running:
                return {"ok": True, "decision": "UNKNOWN"}             # chưa quyết định xong: hỏi lại sau
            return {"ok": True, "decision": "ABORT"}                   # chưa từng thấy tx: presumed abort
        return {"ok": False, "error": f"op không hợp lệ: {op!r}"}

    # -- phục hồi sau reboot (cây quyết định slide 32) ----------------------------------------------------
    def _load_log(self) -> Dict[int, str]:
        """Phần ĐỒNG BỘ của recovery: đọc WAL, nạp quyết định vào bộ nhớ TRƯỚC khi nhận DECISION.
        Tx có START_2PC nhưng chưa có quyết định (chết ở WAIT) -> ghi GLOBAL_ABORT. Trả về {tx: decision} cần gửi lại."""
        started, decided = set(), {}
        for r in self.wal.read_all():
            if r["rec"] == "START_2PC":
                started.add(r["tx"])
            elif r["rec"] in ("GLOBAL_COMMIT", "GLOBAL_ABORT"):
                decided[r["tx"]] = r["rec"].split("_")[1]
        out: Dict[int, str] = {}
        for tx in sorted(started):
            if tx not in decided:
                self.say(f"Recovery: tx {tx} có START_2PC nhưng chưa có quyết định -> Log GLOBAL_ABORT")
                self.wal.append({"rec": "GLOBAL_ABORT", "tx": tx})
                decided[tx] = "ABORT"
            else:
                self.say(f"Recovery: tx {tx} đã có GLOBAL_{decided[tx]} -> gửi lại")
            out[tx] = decided[tx]
        for tx, d in decided.items():
            self.decisions[tx] = d
        return out

    def _resend(self, pending: Dict[int, str]) -> None:
        pids = list(range(1, self.n + 1))
        for tx, d in pending.items():
            self._multicast_decision(tx, d, pids)

    def recover(self) -> None:
        self._resend(self._load_log())

    def start(self) -> "Coordinator":
        pending = self._load_log()                     # nạp log xong rồi mới mở cổng: DECISION không bao giờ trả lời sai
        self.server = transport.serve(self.port, self.handle)
        threading.Thread(target=self._resend, args=(pending,), daemon=True).start()
        return self

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()


def run_coordinator(wal_path: str, port: int = COORD_PORT, base: int = 9600) -> None:
    """Điểm vào cho process riêng."""
    Coordinator(wal_path, port=port, base=base).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
