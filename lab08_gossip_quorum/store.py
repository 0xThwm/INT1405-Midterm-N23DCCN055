"""Logic thuần: luật Gifford, so sánh version, Store (value/version/tombstone)."""

from __future__ import annotations

import json
import threading
from typing import Dict, List, Optional, Tuple


# --------------------------------------------------------------------------- #
# Logic thuần (không I/O) - dễ test
# --------------------------------------------------------------------------- #
def validate_quorum(n: int, nr: int, nw: int) -> None:
    """Kiểm tra luật Gifford. Ném ValueError nếu cấu hình không an toàn."""
    if not (1 <= nr <= n and 1 <= nw <= n):
        raise ValueError(f"NR, NW phải trong [1, N={n}] (nhận NR={nr}, NW={nw})")
    if nr + nw <= n:
        raise ValueError(f"Vi phạm Luật 1: NR+NW={nr + nw} phải > N={n}")
    if nw * 2 <= n:
        raise ValueError(f"Vi phạm Luật 2: NW={nw} phải > N/2={n / 2}")


def newer(a: dict, b: Optional[dict]) -> bool:
    """Entry a có 'mới hơn' b không? Version lớn hơn thắng; hòa version -> tie-break
    xác định (tombstone thắng, rồi so giá trị) để mọi replica chọn CÙNG một bản."""
    if b is None:
        return True
    ka = (a["version"], bool(a["is_tombstone"]), json.dumps(a["value"], sort_keys=True))
    kb = (b["version"], bool(b["is_tombstone"]), json.dumps(b["value"], sort_keys=True))
    return ka > kb


class Store:
    """key -> {value, version, is_tombstone}. An toàn đa luồng."""

    def __init__(self) -> None:
        self.data: Dict[str, dict] = {}
        self.lock = threading.Lock()

    def put(self, key: str, entry: dict) -> bool:
        with self.lock:
            if newer(entry, self.data.get(key)):
                self.data[key] = dict(entry)
                return True
            return False

    def put_client(self, key: str, entry: dict) -> bool:
        """Ghi từ client: CHỈ nhận version lớn hơn hẳn. Trùng version mà khác nội dung là ghi
        đồng thời -> từ chối để client thử lại với version cao hơn (không âm thầm ghi đè bản
        đã ACK). Tie-break của newer() chỉ dùng cho gossip, để các replica hội tụ."""
        with self.lock:
            cur = self.data.get(key)
            if cur is None or entry["version"] > cur["version"]:
                self.data[key] = dict(entry)
                return True
            return False

    def get(self, key: str) -> Optional[dict]:
        with self.lock:
            e = self.data.get(key)
            return dict(e) if e else None

    def version(self, key: str) -> int:
        with self.lock:
            e = self.data.get(key)
            return e["version"] if e else 0

    def snapshot(self) -> Dict[str, dict]:
        with self.lock:
            return {k: dict(v) for k, v in self.data.items()}

    def merge_push_pull(self, remote: Dict[str, dict]) -> Tuple[Dict[str, dict], List[str]]:
        """PUSH: áp dụng remote vào local. PULL: trả về các entry local mới hơn remote."""
        updated, reply = [], {}
        with self.lock:
            for k, e in remote.items():
                if newer(e, self.data.get(k)):
                    self.data[k] = dict(e)
                    updated.append(k)
            for k, e in self.data.items():
                r = remote.get(k)
                if r is None or newer(e, r):
                    reply[k] = dict(e)
        return reply, updated


def fmt_entry(key: str, e: dict) -> str:
    if e["is_tombstone"]:
        return f"key={key!r} TOMBSTONE (Ver {e['version']})"
    return f"key={key!r} val={e['value']!r} (Ver {e['version']})"
