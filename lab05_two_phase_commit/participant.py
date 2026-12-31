"""Participant: máy trạng thái INIT -> READY -> COMMIT/ABORT, khóa tài nguyên, WAL, phục hồi sau reboot."""
from __future__ import annotations

import os
import threading
import time
from typing import Callable, Dict, Optional

import transport
from config import COORD_PORT, RECOVERY_RETRY_S, participant_port
from transport import log
from wal import WriteAheadLog

INIT, READY, COMMIT, ABORT = "INIT", "READY", "COMMIT", "ABORT"


class Participant:
    def __init__(self, pid: int, wal_path: str, coord_port: int = COORD_PORT, base: int = 9600,
                 quiet: bool = False, crash_hook: Optional[Callable[[], None]] = None):
        self.pid, self.name = pid, f"P{pid}"
        self.wal = WriteAheadLog(wal_path)
        self.coord_port, self.base, self.quiet = coord_port, base, quiet
        self.crash_hook = crash_hook or (lambda: os._exit(1))     # mô phỏng crash: chết ngay, không cleanup
        self.store: Dict[str, object] = {}                        # dữ liệu đã COMMIT
        self.locks: Dict[str, str] = {}                           # key -> tx đang giữ khóa
        self.tx: Dict[int, dict] = {}                             # tx -> {"state", "key", "value"}
        self.crash_after_vote = False
        self.stopped = False
        self.down = False                                         # True: mô phỏng tiến trình đã chết (dùng trong test)
        self.lock = threading.Lock()
        self.server = None

    def say(self, msg: str) -> None:
        if not self.quiet:
            log(f"[{self.name}] {msg}")

    # -- xử lý thông điệp ----------------------------------------------------------------------
    def handle(self, req: dict):
        if self.down:
            return {"ok": False, "error": "crashed"}
        op = req.get("op")
        if op == "VOTE_REQUEST":
            return self._vote(int(req["tx"]), req["key"], req["value"])
        if op in ("GLOBAL_COMMIT", "GLOBAL_ABORT"):
            return self._decide(int(req["tx"]), op == "GLOBAL_COMMIT")
        if op == "HOLD_LOCK":                                     # failure injection: gây xung đột khóa
            with self.lock:
                self.locks[req["key"]] = "ADMIN"
            return {"ok": True}
        if op == "ARM_CRASH":                                     # failure injection: crash sau khi vote COMMIT
            self.crash_after_vote = True
            return {"ok": True}
        if op == "DUMP":
            with self.lock:
                return {"ok": True, "store": dict(self.store), "locks": dict(self.locks),
                        "states": {str(t): v["state"] for t, v in self.tx.items()}}
        return {"ok": False, "error": f"op không hợp lệ: {op!r}"}

    def _vote(self, tx: int, key: str, value):
        with self.lock:
            cur = self.tx.get(tx)
            if cur:                                               # request lặp: trả lại phiếu cũ
                return {"ok": True, "vote": "VOTE_COMMIT" if cur["state"] in (READY, COMMIT) else "VOTE_ABORT"}
            if self.locks.get(key, tx) != tx:                     # khóa đang bị giữ bởi giao dịch khác
                self.wal.append({"rec": "VOTE_ABORT", "tx": tx})
                self.tx[tx] = {"state": ABORT, "key": key, "value": value}
                self.say("Lock Conflict! -> Log VOTE_ABORT -> Reply VOTE_ABORT")
                self.say(f"Tx {tx} state INIT -> ABORT")
                return {"ok": True, "vote": "VOTE_ABORT"}
            self.locks[key] = tx
            self.wal.append({"rec": "VOTE_COMMIT", "tx": tx, "key": key, "value": value})   # WAL trước khi trả lời
            self.tx[tx] = {"state": READY, "key": key, "value": value}
            self.say("Log VOTE_COMMIT -> Reply VOTE_COMMIT")
            self.say(f"Tx {tx} state INIT -> READY")
            if self.crash_after_vote:
                self.say("*** CRASH injected (đã vote COMMIT, chưa nhận quyết định) ***")
                return {"ok": True, "vote": "VOTE_COMMIT"}, self.crash_hook   # crash NGAY SAU khi phiếu đã gửi đi
            return {"ok": True, "vote": "VOTE_COMMIT"}

    def _decide(self, tx: int, commit: bool) -> dict:
        with self.lock:
            cur = self.tx.get(tx)
            if cur and cur["state"] in (COMMIT, ABORT):           # idempotent
                return {"ok": True, "ack": True}
            before = cur["state"] if cur else INIT
            self.wal.append({"rec": "GLOBAL_COMMIT" if commit else "GLOBAL_ABORT", "tx": tx})
            if cur:
                if commit and cur["state"] == READY:
                    self.store[cur["key"]] = cur["value"]
                if self.locks.get(cur["key"]) == tx:
                    del self.locks[cur["key"]]
                cur["state"] = COMMIT if commit else ABORT
            else:
                self.tx[tx] = {"state": COMMIT if commit else ABORT, "key": None, "value": None}
            self.say("Recv GLOBAL_COMMIT -> Apply -> Reply ACK" if commit
                     else "Recv GLOBAL_ABORT -> Rollback -> Reply ACK")
            self.say(f"Tx {tx} state {before} -> {COMMIT if commit else ABORT}")
            return {"ok": True, "ack": True}

    # -- phục hồi sau reboot (cây quyết định slide 32) ---------------------------------------------------------------
    def recover(self) -> None:
        records = self.wal.read_all()
        if not records:
            return                                                # crash ở INIT: không có log => ABORT cục bộ
        last: Dict[int, dict] = {}
        for r in records:
            t = r["tx"]
            if r["rec"] in ("VOTE_COMMIT", "VOTE_ABORT"):
                last[t] = {"state": READY if r["rec"] == "VOTE_COMMIT" else ABORT,
                           "key": r.get("key"), "value": r.get("value")}
            elif t in last:
                last[t]["state"] = COMMIT if r["rec"] == "GLOBAL_COMMIT" else ABORT
            elif r["rec"] == "GLOBAL_ABORT":                  # ABORT tới trước khi vote: vẫn phải nhớ
                last[t] = {"state": ABORT, "key": None, "value": None}
        in_doubt = []
        with self.lock:
            for t, info in last.items():
                self.tx[t] = info
                if info["state"] == COMMIT:
                    self.store[info["key"]] = info["value"]       # redo giao dịch đã commit
                elif info["state"] == READY:
                    self.locks[info["key"]] = t                   # giữ lại khóa cho tới khi biết quyết định
                    in_doubt.append(t)
        self.say(f"Recovery: replay WAL ({len(records)} bản ghi) -> store={self.store}")
        for t in in_doubt:
            self.say(f"Recovery: tx {t} ở trạng thái READY (in doubt) -> hỏi Coordinator")
            threading.Thread(target=self._resolve_in_doubt, args=(t,), daemon=True).start()

    def _resolve_in_doubt(self, tx: int) -> None:
        while self.tx[tx]["state"] == READY and not self.stopped:
            r = transport.rpc(self.coord_port, {"op": "DECISION", "tx": tx})
            if r and r.get("decision") in ("COMMIT", "ABORT"):
                self.say(f"Recovery: Coordinator trả lời GLOBAL_{r['decision']} cho tx {tx}")
                self._decide(tx, r["decision"] == "COMMIT")
                return
            time.sleep(RECOVERY_RETRY_S)                          # coordinator chưa quyết định/không liên lạc được

    def start(self) -> "Participant":
        self.recover()
        self.server = transport.serve(participant_port(self.pid, self.base), self.handle)
        return self

    def stop(self) -> None:
        self.stopped = True
        if self.server:
            self.server.shutdown()
            self.server.server_close()


def run_participant(pid: int, wal_path: str, coord_port: int = COORD_PORT, base: int = 9600) -> None:
    """Điểm vào cho process riêng."""
    Participant(pid, wal_path, coord_port, base).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
