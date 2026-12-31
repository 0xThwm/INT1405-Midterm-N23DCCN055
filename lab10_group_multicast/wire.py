from __future__ import annotations

import json
import socket
import struct


def frame(obj: dict) -> bytes:
    d = json.dumps(obj).encode()
    return struct.pack(">I", len(d)) + d


def send_msg(sock: socket.socket, obj: dict) -> None:
    sock.sendall(frame(obj))


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise ConnectionError("closed")
        buf += c
    return buf


def recv_msg(sock: socket.socket) -> dict:
    (n,) = struct.unpack(">I", _recv_exact(sock, 4))
    if n > (1 << 22):
        raise ValueError("message quá lớn")
    return json.loads(_recv_exact(sock, n).decode())


def log(msg: str) -> None:
    print(msg, flush=True)
