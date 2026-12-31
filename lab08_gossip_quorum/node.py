"""ReplicaNode: xử lý request, gossip thread push-pull anti-entropy."""

from __future__ import annotations

import random
import sys
import threading

from config import BASE_PORT, GOSSIP_INTERVAL, HOST, N_NODES, port_of
from store import Store, fmt_entry
from transport import _Handler, _Server, rpc


# --------------------------------------------------------------------------- #
# Replica node
# --------------------------------------------------------------------------- #
class ReplicaNode:
    def __init__(self, node_id: int, n: int = N_NODES, base_port: int = BASE_PORT,
                 gossip_interval: float = GOSSIP_INTERVAL, quiet: bool = False) -> None:
        self.id, self.n, self.base = node_id, n, base_port
        self.name = f"S{node_id}"
        self.store = Store()
        self.interval = gossip_interval
        self.quiet = quiet
        self._stop = threading.Event()

    def log(self, msg: str) -> None:
        if not self.quiet:
            sys.stdout.write(msg + "\n")          # 1 lệnh ghi/dòng: log 5 process không dính nhau
            sys.stdout.flush()

    # -- xử lý request -------------------------------------------------------
    def handle(self, req: dict) -> dict:
        op = req.get("op")
        if op == "VERSION":
            return {"ok": True, "version": self.store.version(req["key"])}
        if op == "PUT":
            entry = {"value": req.get("value"), "version": int(req["version"]),
                     "is_tombstone": bool(req.get("tombstone", False))}
            applied = self.store.put_client(req["key"], entry)
            return {"ok": True, "applied": applied, "version": entry["version"],
                    "current": self.store.get(req["key"])}
        if op == "GET":
            e = self.store.get(req["key"])
            return {"ok": True, "found": e is not None, "entry": e}
        if op == "GOSSIP":
            reply, updated = self.store.merge_push_pull(req["state"])
            if updated:
                self.log(f"[GOSSIP] {self.name} applied PUSH: {len(updated)} newer entries")
            for k in updated:
                self.log(f"[{self.name}] Memory State Updated -> "
                         f"{fmt_entry(k, self.store.get(k))}")
            return {"ok": True, "state": reply}
        if op == "DUMP":
            return {"ok": True, "state": self.store.snapshot()}
        return {"ok": False, "error": f"op không hợp lệ: {op!r}"}

    # -- gossip thread --------------------------------------------------------
    def _gossip_loop(self) -> None:
        rng = random.Random()
        while not self._stop.wait(self.interval):
            peers = [i for i in range(1, self.n + 1) if i != self.id]
            peer = rng.choice(peers)
            self.log(f"[GOSSIP] {self.name} initiates Push-Pull Anti-Entropy with S{peer}...")
            resp = rpc(port_of(peer, self.base), {"op": "GOSSIP", "state": self.store.snapshot()})
            if not resp or not resp.get("ok"):
                continue                                  # peer chết -> thử vòng sau
            if resp["state"]:
                self.log(f"[GOSSIP] {self.name} <- S{peer}: PULL {len(resp['state'])} newer entries")
            for k, e in resp["state"].items():            # PULL
                if self.store.put(k, e):
                    self.log(f"[{self.name}] Memory State Updated -> {fmt_entry(k, e)}")

    def serve_forever(self) -> None:
        srv = _Server((HOST, port_of(self.id, self.base)), _Handler)
        srv.node = self                                   # type: ignore[attr-defined]
        threading.Thread(target=self._gossip_loop, daemon=True).start()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            self._stop.set()
            srv.server_close()


def run_replica(node_id: int, base_port: int, interval: float, quiet: bool) -> None:
    ReplicaNode(node_id, base_port=base_port, gossip_interval=interval,
                quiet=quiet).serve_forever()
