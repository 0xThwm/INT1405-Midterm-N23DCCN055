"""KDC: cấp session key K_AB và ticket."""

from __future__ import annotations

import json
import os
import socket
import time
from typing import Dict

from config import TICKET_LIFETIME
from crypto import b64e, seal
from wire import log, recv_msg, send_msg


# --------------------------------------------------------------------------- #
# KDC
# --------------------------------------------------------------------------- #
class KDC:
    def __init__(self, keys: Dict[str, bytes], lifetime: float = TICKET_LIFETIME):
        self.keys, self.lifetime = keys, lifetime

    def handle(self, sock: socket.socket) -> None:
        req = recv_msg(sock)
        a, b, ra = req.get("from"), req.get("to"), req.get("nonce")
        if req.get("type") != "KDC_REQ" or a not in self.keys or b not in self.keys \
                or not isinstance(ra, int):
            send_msg(sock, {"type": "ERROR", "reason": "yêu cầu/principal không hợp lệ"})
            log(f"[KDC] Rejected request from={a!r} to={b!r}")
            return
        k_ab = os.urandom(32)
        ticket = seal(self.keys[b], json.dumps(
            {"k": b64e(k_ab), "from": a, "exp": time.time() + self.lifetime}).encode(),
            b"ticket")
        reply = seal(self.keys[a], json.dumps(
            {"nonce": ra, "to": b, "k": b64e(k_ab), "ticket": b64e(ticket)}).encode(),
            b"kdc-reply")
        # log TRƯỚC khi gửi: nếu không, trace của client có thể in ra trước trace của KDC
        log(f"[KDC] Ticket_{b} Generated | Session Key K_AB Created.")
        send_msg(sock, {"type": "KDC_REP", "blob": b64e(reply)})
