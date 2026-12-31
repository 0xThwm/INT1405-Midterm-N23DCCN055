"""SecureServer: kiểm ticket, thử thách nonce, RPC có chống replay."""

from __future__ import annotations

import hashlib
import json
import secrets
import socket
import threading
import time
from typing import Dict, Optional, Tuple

from config import REPLAY_WINDOW
from crypto import b64d, b64e, seal, unseal
from errors import AuthError
from wire import log, recv_msg, send_msg


# --------------------------------------------------------------------------- #
# Secure Resource Server
# --------------------------------------------------------------------------- #
class SecureServer:
    def __init__(self, name: str, key: bytes, window: float = REPLAY_WINDOW):
        self.name, self.key, self.window = name, key, window
        self.db: Dict[str, object] = {}
        self.db_lock = threading.Lock()
        self.seen: Dict[Tuple[str, str], float] = {}     # (sid, nonce) -> timestamp
        self.seen_lock = threading.Lock()

    # -- anti-replay ----------------------------------------------------------
    def check_fresh(self, sid: str, nonce: str, ts: float, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        if abs(now - ts) > self.window:
            raise AuthError("timestamp ngoài cửa sổ cho phép (stale/future)")
        with self.seen_lock:
            for k in [k for k, t in self.seen.items() if t < now - self.window]:
                del self.seen[k]                          # nonce hết hạn: timestamp check chặn rồi
            if (sid, nonce) in self.seen:
                raise AuthError("REPLAY DETECTED: nonce đã dùng")
            self.seen[(sid, nonce)] = ts

    # -- RPC ------------------------------------------------------------------
    def execute(self, method: str, args: list):
        with self.db_lock:
            if method == "Write" and len(args) == 2 and isinstance(args[0], str):
                self.db[args[0]] = args[1]
                return "OK"
            if method == "Read" and len(args) == 1:
                return self.db.get(args[0])
        raise AuthError(f"method/tham số không hợp lệ: {method!r}")

    # -- kết nối --------------------------------------------------------------
    def handle(self, sock: socket.socket) -> None:
        hello = recv_msg(sock)
        if hello.get("type") != "HELLO":
            raise AuthError("thiếu HELLO")
        try:
            t = json.loads(unseal(self.key, b64d(hello["ticket"]), b"ticket"))
            k_ab, client, exp = b64d(t["k"]), t["from"], float(t["exp"])
        except (AuthError, KeyError, ValueError) as e:
            log(f"[SERVER] Invalid Ticket rejected ({e})")
            send_msg(sock, {"type": "ERROR", "reason": "ticket không hợp lệ"})
            return
        if exp < time.time():
            log("[SERVER] Expired Ticket rejected")
            send_msg(sock, {"type": "ERROR", "reason": "ticket hết hạn"})
            return

        # thử thách nonce: chứng minh phía kia thực sự nắm K_AB (ticket đơn thuần có thể bị replay)
        r_b = secrets.randbits(32)
        send_msg(sock, {"type": "CHALLENGE",
                        "blob": b64e(seal(k_ab, json.dumps({"rb": r_b}).encode(), b"challenge"))})
        try:
            resp = recv_msg(sock)
            ans = json.loads(unseal(k_ab, b64d(resp["blob"]), b"response"))
            if ans.get("rb_minus_1") != r_b - 1:
                raise AuthError("trả lời thử thách sai")
        except (AuthError, KeyError, ValueError):
            log("[SERVER] Challenge FAILED -> handshake aborted")
            send_msg(sock, {"type": "ERROR", "reason": "challenge failed"})
            return
        log(f"[SERVER] Ticket_{self.name} Decrypted | Nonce Challenge R_B = {r_b} Verified.")
        send_msg(sock, {"type": "READY",
                        "blob": b64e(seal(k_ab, b'{"ok":true}', b"ready"))})

        sid = hashlib.sha256(k_ab).hexdigest()[:16]
        while True:                                       # vòng lặp RPC
            msg = recv_msg(sock)
            try:
                req = json.loads(unseal(k_ab, b64d(msg["blob"]), b"rpc-req"))
                self.check_fresh(sid, req["nonce"], float(req["ts"]))
                result = self.execute(req["method"], req["args"])
                log("[SERVER] HMAC Verified OK | Decrypted RPC Execution Successful.")
                body = {"result": result, "nonce": req["nonce"], "ts": time.time()}
                send_msg(sock, {"type": "RPC_REP",
                                "blob": b64e(seal(k_ab, json.dumps(body).encode(), b"rpc-resp"))})
            except (AuthError, KeyError, ValueError, TypeError) as e:
                log(f"[SERVER] Packet DROPPED: {e}")
                send_msg(sock, {"type": "ERROR", "reason": str(e)})
