"""Stable storage: Write-Ahead Log ghi ĐỒNG BỘ (append + flush + fsync) mỗi bản ghi 1 dòng JSON."""
from __future__ import annotations

import json
import os
import threading
from typing import List


class WriteAheadLog:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._cut_torn_tail()

    def _cut_torn_tail(self) -> None:
        """Crash giữa lúc ghi để lại dòng cuối dở dang. Phải cắt bỏ trước khi append tiếp, nếu không
        bản ghi mới dính vào dòng rác và lần recovery sau mất toàn bộ phần phía sau."""
        if not os.path.exists(self.path):
            return
        with open(self.path, "rb+") as f:
            data = f.read()
            if data and not data.endswith(b"\n"):
                f.truncate(data.rfind(b"\n") + 1)
                f.flush()
                os.fsync(f.fileno())

    def append(self, record: dict) -> None:
        """Chỉ trả về sau khi bản ghi đã xuống đĩa. Quy tắc WAL: gọi hàm này TRƯỚC khi gửi message."""
        line = json.dumps(record, sort_keys=True) + "\n"
        with self.lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def read_all(self) -> List[dict]:
        """Đọc lại toàn bộ log; bỏ qua dòng cuối bị cắt dở (crash giữa lúc ghi)."""
        if not os.path.exists(self.path):
            return []
        out = []
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    break
        return out
