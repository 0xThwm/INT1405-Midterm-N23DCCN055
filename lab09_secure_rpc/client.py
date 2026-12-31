"""SecureClient: xin ticket, handshake, gọi RPC an toàn."""

from __future__ import annotations

import json
import os
import secrets
import socket
import time
from typing import Optional

from config import HOST, KDC_PORT, SERVER_PORT, SOCK_TIMEOUT
from crypto import b64d, b64e, seal, unseal
from errors import AuthError, RPCError
from wire import frame, log, recv_msg, send_msg


class SecureClient:
    def __init__(self, name: str, key: bytes, kdc_port=KDC_PORT, server_port=SERVER_PORT,
                 verbose: bool = True):
        self.name, self.key = name, key
        self.kdc_port, self.server_port = kdc_port, server_port
        self.verbose = verbose
        self.k_ab: Optional[bytes] = None
        self.ticket: Optional[bytes] = None
        self.sock: Optional[socket.socket] = None
        self.last_frame: bytes = b""

    def log(self, m: str) -> None:
        if self.verbose:
            log(m)

    def get_ticket(self, server: str) -> None:
        r_a = secrets.randbits(32)
        self.log(f"[CLIENT] Requesting Session Key for Server_{server} from KDC "
                 f"(Nonce R_A = {r_a})...")
        with socket.create_connection((HOST, self.kdc_port), timeout=SOCK_TIMEOUT) as s:
            send_msg(s, {"type": "KDC_REQ", "from": self.name, "to": server, "nonce": r_a})
            rep = recv_msg(s)
        if rep.get("type") != "KDC_REP":
            raise RPCError(f"KDC từ chối: {rep.get('reason')}")
        body = json.loads(unseal(self.key, b64d(rep["blob"]), b"kdc-reply"))
        # chống replay phản hồi KDC cũ & chống bị đánh tráo đích đến
        if body["nonce"] != r_a or body["to"] != server:
            raise AuthError("phản hồi KDC không khớp nonce/đích (có thể bị replay)")
        self.k_ab, self.ticket = b64d(body["k"]), b64d(body["ticket"])
        self.log(f"[CLIENT] Decrypted Response | Ticket_{server} Forwarded to Server_{server}.")

    def connect(self, server: str = "Bob") -> None:
        if self.ticket is None:
            self.get_ticket(server)
        self.close()
        self.sock = socket.create_connection((HOST, self.server_port), timeout=SOCK_TIMEOUT)
        send_msg(self.sock, {"type": "HELLO", "ticket": b64e(self.ticket)})
        ch = recv_msg(self.sock)
        if ch.get("type") != "CHALLENGE":
            raise RPCError(f"handshake thất bại: {ch.get('reason')}")
        r_b = json.loads(unseal(self.k_ab, b64d(ch["blob"]), b"challenge"))["rb"]
        send_msg(self.sock, {"type": "RESPONSE", "blob": b64e(
            seal(self.k_ab, json.dumps({"rb_minus_1": r_b - 1}).encode(), b"response"))})
        ok = recv_msg(self.sock)
        if ok.get("type") != "READY":
            raise RPCError(f"handshake thất bại: {ok.get('reason')}")
        unseal(self.k_ab, b64d(ok["blob"]), b"ready")
        self.log(f"[CLIENT] Secure Channel Established with Server_{server}!")

    def call(self, method: str, *args):
        nonce = os.urandom(16).hex()
        body = {"method": method, "args": list(args), "nonce": nonce, "ts": time.time()}
        sealed = seal(self.k_ab, json.dumps(body).encode(), b"rpc-req")
        self.last_frame = frame({"type": "RPC", "blob": b64e(sealed)})
        self.log(f"[CLIENT] Wire: IV={sealed[:16].hex()} | AES-CBC ciphertext={sealed[16:-32][:16].hex()}... "
                 f"({len(sealed) - 48} bytes) | HMAC-SHA256={sealed[-32:].hex()[:32]}...")
        self.log(f"[CLIENT] Executing Secure RPC: {method}{args} | "
                 f"Encrypted Payload + HMAC Sent.")
        self.sock.sendall(self.last_frame)
        return self._read_reply(nonce)

    def _read_reply(self, nonce: str):
        rep = recv_msg(self.sock)
        if rep.get("type") != "RPC_REP":
            raise RPCError(rep.get("reason", "lỗi không rõ"))
        body = json.loads(unseal(self.k_ab, b64d(rep["blob"]), b"rpc-resp"))
        if body["nonce"] != nonce:
            raise AuthError("phản hồi không khớp request")
        return body["result"]

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.close()
            finally:
                self.sock = None
