"""QuorumClient: ghi/đọc/xóa theo Gifford quorum."""

from __future__ import annotations

import random
import time
from typing import Dict, List, Optional, Tuple

from config import BASE_PORT, N_NODES, port_of
from store import newer, validate_quorum
from transport import rpc


# --------------------------------------------------------------------------- #
# Client proxy: Gifford quorum voting
# --------------------------------------------------------------------------- #
class QuorumError(Exception):
    pass


class QuorumClient:
    def __init__(self, n: int = N_NODES, base_port: int = BASE_PORT, verbose: bool = True):
        self.n, self.base, self.verbose = n, base_port, verbose

    def log(self, msg: str) -> None:
        if self.verbose:
            print(msg, flush=True)

    def _order(self, prefer: Optional[List[int]]) -> List[int]:
        ids = list(range(1, self.n + 1))
        if prefer:
            return list(prefer) + [i for i in ids if i not in prefer]
        return ids

    def _collect(self, need: int, msg: dict, prefer: Optional[List[int]]
                 ) -> List[Tuple[int, dict]]:
        """Hỏi lần lượt các replica (theo thứ tự ưu tiên, bỏ qua node chết) cho tới khi
        đủ `need` phản hồi. Không đủ -> QuorumError (hệ thống không thể đảm bảo)."""
        got: List[Tuple[int, dict]] = []
        for i in self._order(prefer):
            r = rpc(port_of(i, self.base), msg)
            if r and r.get("ok"):
                got.append((i, r))
                if len(got) == need:
                    return got
        raise QuorumError(f"Không đủ quorum: cần {need}, chỉ có {len(got)} replica phản hồi")

    # -- ghi: lấy version cao nhất từ NW replica, +1, ghi lại NW replica ---------
    def _write(self, key: str, value, tombstone: bool, nw: int, nr: int,
               prefer: Optional[List[int]]) -> int:
        validate_quorum(self.n, nr, nw)
        # Bước 1: khảo sát version qua NW replica. Vì NW > N/2 nên giao với MỌI write
        # quorum trước đó => thấy version mới nhất => version mới là duy nhất & tăng dần.
        mine = None
        for attempt in range(20):
            votes = self._collect(nw, {"op": "VERSION", "key": key}, prefer)
            new_ver = max(r["version"] for _, r in votes) + 1
            mine = {"value": value, "version": new_ver, "is_tombstone": tombstone}
            # Bước 2: ghi vào CHÍNH các replica đó.
            acks, conflict = [], False
            for i, _ in votes:
                r = rpc(port_of(i, self.base),
                        {"op": "PUT", "key": key, "value": value,
                         "version": new_ver, "tombstone": tombstone})
                if not (r and r.get("ok")):
                    continue
                # Bị từ chối vì replica đang giữ bản KHÁC có version >= bản của mình = có ghi đồng thời.
                # (Trùng y hệt bản của mình - do gossip mang tới trước - vẫn tính là ACK.)
                if r["applied"] or r.get("current") == mine:
                    acks.append(i)
                else:
                    conflict = True
            if conflict:
                self.log(f"[CLIENT] Write conflict at Ver {new_ver} -> retry with higher version")
                time.sleep(random.uniform(0.005, 0.02) * (attempt + 1))
                continue
            if len(acks) < nw:                            # replica sập giữa chừng
                raise QuorumError(f"Write không đạt NW={nw}: chỉ {len(acks)} ACK {acks}")
            self.log("  " + " | ".join(f"[S{i}] Write ACK Ver {new_ver}" for i in acks))
            return new_ver
        raise QuorumError("Write bị xung đột liên tục, hãy thử lại")

    def write(self, key: str, value, nw: int, nr: Optional[int] = None,
              prefer: Optional[List[int]] = None) -> int:
        nr = nr if nr is not None else self.n - nw + 1    # NR nhỏ nhất thỏa Luật 1
        self.log(f"[CLIENT] Write key={key!r} val={value!r} (NW={nw})")
        return self._write(key, value, False, nw, nr, prefer)

    def delete(self, key: str, nw: int, nr: Optional[int] = None,
               prefer: Optional[List[int]] = None) -> int:
        nr = nr if nr is not None else self.n - nw + 1
        self.log(f"[CLIENT] Delete key={key!r} (NW={nw})")
        ver = self._write(key, None, True, nw, nr, prefer)
        self.log(f"[CLIENT] Delete key={key!r} -> Written as Tombstone (Ver {ver})")
        return ver

    # -- đọc: lấy NR replica, trả entry có version cao nhất -----------------------
    def read(self, key: str, nr: int, nw: Optional[int] = None,
             prefer: Optional[List[int]] = None):
        nw = nw if nw is not None else self.n - nr + 1
        validate_quorum(self.n, nr, nw)
        votes = self._collect(nr, {"op": "GET", "key": key}, prefer)
        best = None
        for _, r in votes:
            e = r.get("entry")
            if e and newer(e, best):
                best = e
        who = ",".join(f"S{i}" for i, _ in votes)
        if best is None or best["is_tombstone"]:
            why = f" (tombstone Ver {best['version']})" if best else ""
            self.log(f"[CLIENT] Read key={key!r} (NR={nr}, from {who}) -> NOT FOUND{why}")
            return None
        self.log(f"[CLIENT] Read key={key!r} (NR={nr}, from {who}) -> {best['value']!r} "
                 f"(Ver {best['version']})")
        return best["value"]

    def dump(self, node_id: int) -> Optional[Dict[str, dict]]:
        r = rpc(port_of(node_id, self.base), {"op": "DUMP"})
        return r["state"] if r else None
