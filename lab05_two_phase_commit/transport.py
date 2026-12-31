"""Khung TCP: mỗi request là 1 dòng JSON, mỗi response là 1 dòng JSON."""
from __future__ import annotations

import json
import socket
import socketserver
import sys
import threading
from typing import Callable, Optional

from config import HOST, RPC_TIMEOUT_S


def log(msg: str) -> None:
    sys.stdout.write(msg + "\n")          # 1 lệnh ghi/dòng để log của các process không dính nhau
    sys.stdout.flush()


def rpc(port: int, msg: dict, timeout: float = RPC_TIMEOUT_S) -> Optional[dict]:
    """None nghĩa là không phản hồi (tiến trình chết hoặc quá hạn timeout)."""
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


class _TCP(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(port: int, handler: Callable[[dict], object]) -> _TCP:
    class H(socketserver.StreamRequestHandler):
        def handle(self):
            after = None
            try:
                resp = handler(json.loads(self.rfile.readline(1 << 16).decode()))
                if isinstance(resp, tuple):                # (response, callback chạy NGAY SAU khi đã gửi response)
                    resp, after = resp
            except Exception as exc:
                resp = {"ok": False, "error": str(exc)}
            self.wfile.write((json.dumps(resp) + "\n").encode())
            if after:
                after()
    srv = _TCP((HOST, port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
