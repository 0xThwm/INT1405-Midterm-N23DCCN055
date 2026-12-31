from __future__ import annotations

import random
import sys
import threading
import time
from typing import List, Optional

import transport
from config import BASE_PORT, COORD_WAIT_S, HEARTBEAT_S, N_NODES, RPC_TIMEOUT_S


def port_of(pid: int, base: int = BASE_PORT) -> int:
    return base + pid


def names(pids: List[int]) -> str:
    return ", ".join(f"P{p}" for p in pids)


class BullyNode:
    def __init__(self, pid: int, n: int = N_NODES, base_port: int = BASE_PORT,
                 heartbeat: float = HEARTBEAT_S, rpc_timeout: float = RPC_TIMEOUT_S,
                 coord_wait: float = COORD_WAIT_S, quiet: bool = False):
        self.pid, self.n, self.base = pid, n, base_port
        self.heartbeat, self.rpc_timeout, self.coord_wait, self.quiet = heartbeat, rpc_timeout, coord_wait, quiet
        self.leader = n                                   # ban đầu mọi tiến trình tin leader là id lớn nhất
        self.electing = False
        self.lock = threading.Lock()
        self.stop_evt = threading.Event()
        self.server = None

    def log(self, msg: str) -> None:
        if not self.quiet:
            sys.stdout.write(f"[P{self.pid}] {msg}\n")     # 1 lệnh ghi/dòng để log các process không dính nhau
            sys.stdout.flush()

    def _rpc(self, pid: int, msg: dict):
        return transport.rpc(port_of(pid, self.base), msg, self.rpc_timeout)

    # -- xử lý thông điệp ----------------------------------------------------------
    def handle(self, req: dict) -> dict:
        op = req.get("op")
        if op == "PING":
            return {"ok": True}
        if op == "STATUS":
            return {"ok": True, "leader": self.leader}
        if op == "ELECTION":
            src = int(req["from"])
            if self.leader == self.pid:                   # đã là leader: báo lại cho người hỏi, khỏi bầu lại
                self.log(f"Recv ELECTION -> Reply OK (from P{src}; đã là leader, gửi lại COORDINATOR cho P{src})")
                threading.Thread(target=self._rpc, args=(src, {"op": "COORDINATOR", "leader": self.pid}),
                                 daemon=True).start()
            else:
                self.log(f"Recv ELECTION -> Reply OK (from P{src})")
                threading.Thread(target=self.start_election, daemon=True).start()
            return {"ok": True, "answer": "OK"}
        if op == "COORDINATOR":
            leader = int(req["leader"])
            if leader > self.pid:                         # chỉ chấp nhận leader có id cao hơn mình
                with self.lock:
                    again = self.leader == leader and not self.electing
                    self.leader, self.electing = leader, False
                self.log(f"Recv COORDINATOR -> leader is P{leader}" + (" (xác nhận lại)" if again else ""))
            return {"ok": True}
        return {"ok": False, "error": f"op không hợp lệ: {op!r}"}

    # -- bầu cử -----------------------------------------------------------------------
    def start_election(self) -> None:
        with self.lock:
            if self.electing:
                return
            self.electing = True
        higher = [j for j in range(self.pid + 1, self.n + 1)]
        got_ok, silent = False, []
        if higher:
            self.log(f"Send ELECTION -> {names(higher)}")
        for j in higher:
            r = self._rpc(j, {"op": "ELECTION", "from": self.pid})
            if r and r.get("answer") == "OK":
                got_ok = True
                self.log(f"Recv OK from P{j}")
            else:
                silent.append(j)
        if not got_ok:
            if silent:
                self.log(f"Timeout waiting for {names(silent)} -> NEW LEADER!")
            else:
                self.log("Không có tiến trình cao hơn -> NEW LEADER!")
            self._become_leader()
            return
        deadline = time.time() + self.coord_wait         # có người cao hơn trả lời OK: chờ họ thông báo
        while time.time() < deadline and not self.stop_evt.is_set():
            if not self.electing:
                return
            time.sleep(0.05)
        if self.electing and not self.stop_evt.is_set():
            self.log("Hết hạn chờ COORDINATOR -> bầu lại")
            with self.lock:
                self.electing = False
            self.start_election()

    def _become_leader(self) -> None:
        with self.lock:
            self.leader, self.electing = self.pid, False
        lower = list(range(1, self.pid))
        if lower:
            self.log(f"Broadcast COORDINATOR victory to {names(lower)}")
        for j in lower:
            self._rpc(j, {"op": "COORDINATOR", "leader": self.pid})

    # -- phát hiện lỗi bằng heartbeat -------------------------------------------------------
    def _monitor(self) -> None:
        time.sleep(random.uniform(0, self.heartbeat))     # lệch pha để các tiến trình không đồng loạt phát hiện
        while not self.stop_evt.wait(self.heartbeat):
            leader = self.leader
            if self.electing:
                continue
            if leader == self.pid:                        # leader treo rồi chạy lại: có ai đã theo người khác?
                self._rejoin_check()
                continue
            r = self._rpc(leader, {"op": "PING"})
            if not (r and r.get("ok")):
                self.log("Timeout detected! Initiating Election...")
                self.start_election()

    def _rejoin_check(self) -> None:
        """Tiến trình hồi phục: nếu cụm đang theo một leader có id THẤP hơn mình thì "bully" giành lại.
        Lúc cả cụm khởi động lần đầu mọi node đều báo leader = n nên không phát sinh bầu cử thừa."""
        for j in range(1, self.n + 1):
            if j == self.pid or self.stop_evt.is_set():
                continue
            r = self._rpc(j, {"op": "STATUS"})
            if r and r.get("leader", self.n) < self.pid:
                self.log(f"Rejoined: cụm đang theo P{r['leader']} (id thấp hơn) -> Initiating Election...")
                self.start_election()
                return

    def start(self) -> "BullyNode":
        self.server = transport.serve(port_of(self.pid, self.base), self.handle)
        threading.Thread(target=self._monitor, daemon=True).start()
        threading.Thread(target=self._rejoin_check, daemon=True).start()
        return self

    def stop(self) -> None:
        self.stop_evt.set()
        if self.server:
            self.server.shutdown()
            self.server.server_close()


def run_node(pid: int, base_port: int = BASE_PORT, heartbeat: float = HEARTBEAT_S) -> None:
    BullyNode(pid, base_port=base_port, heartbeat=heartbeat).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
