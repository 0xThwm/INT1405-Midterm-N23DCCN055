"""Framing 4 byte độ dài + JSON, TCP server helper, log."""

from __future__ import annotations

import json
import socket
import socketserver
import struct
from typing import Callable

from config import HOST, SOCK_TIMEOUT
from errors import AuthError


# --------------------------------------------------------------------------- #
# Framing: 4 byte độ dài + JSON
# --------------------------------------------------------------------------- #
def frame(obj: dict) -> bytes:
    data = json.dumps(obj).encode()
    return struct.pack(">I", len(data)) + data


def send_msg(sock: socket.socket, obj: dict) -> None:
    sock.sendall(frame(obj))


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("kết nối đóng")
        buf += chunk
    return buf


def recv_msg(sock: socket.socket) -> dict:
    (n,) = struct.unpack(">I", _recv_exact(sock, 4))
    if n > (1 << 20):
        raise AuthError("message quá lớn")
    return json.loads(_recv_exact(sock, n).decode())


def log(msg: str) -> None:
    print(msg, flush=True)


class _TCP(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def make_server(port: int, fn: Callable[[socket.socket], None]) -> _TCP:
    class H(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(SOCK_TIMEOUT)
            try:
                fn(self.request)
            except (ConnectionError, socket.timeout, OSError):
                pass
            except AuthError as e:
                log(f"[SERVER] Connection dropped: {e}")
    return _TCP((HOST, port), H)
