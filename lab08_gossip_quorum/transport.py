"""TCP helper: rpc() phía client, handler/server phía replica."""

from __future__ import annotations

import json
import socket
import socketserver
from typing import Optional

from config import HOST, RPC_TIMEOUT


# --------------------------------------------------------------------------- #
# TCP helpers
# --------------------------------------------------------------------------- #
def rpc(port: int, msg: dict, timeout: float = RPC_TIMEOUT) -> Optional[dict]:
    """Gửi 1 request, nhận 1 response. Trả None nếu replica không phản hồi."""
    try:
        with socket.create_connection((HOST, port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps(msg) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
            return json.loads(buf.decode()) if buf else None
    except (OSError, ValueError):
        return None


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            line = self.rfile.readline(1 << 20)
            if not line:
                return
            req = json.loads(line.decode())
            resp = self.server.node.handle(req)          # type: ignore[attr-defined]
        except Exception as exc:                         # không để 1 request lỗi làm sập node
            resp = {"ok": False, "error": str(exc)}
        self.wfile.write((json.dumps(resp) + "\n").encode())


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
