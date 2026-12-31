"""GroupClient: kết nối, nhận rekey/multicast qua reader thread."""

from __future__ import annotations

import os
import queue
import socket
import threading
from typing import List, Optional, Tuple

from config import HOST, PORT
from crypto import leaf_key_from_secret, make_mac
from key_holder import KeyHolder
from wire import log, recv_msg, send_msg


# --------------------------------------------------------------------------- #
# Group client
# --------------------------------------------------------------------------- #
class GroupClient:
    def __init__(self, member: int, port: int = PORT, verbose: bool = True,
                 secret: Optional[bytes] = None):
        self.id, self.port, self.verbose = member, port, verbose
        self.leaf_key = leaf_key_from_secret(secret or f"member-{member}-secret".encode())
        self.holder: Optional[KeyHolder] = None
        self.sock: Optional[socket.socket] = None
        self.replies: "queue.Queue[dict]" = queue.Queue()
        self.inbox: List[Tuple[int, str]] = []
        self.cond = threading.Condition()

    def log(self, m: str) -> None:
        if self.verbose:
            log(m)

    def _signed(self, kind: str, text: str = "") -> dict:
        nonce = os.urandom(8).hex()
        m = {"type": kind, "id": self.id, "nonce": nonce,
             "mac": make_mac(self.leaf_key, kind, self.id, nonce, text.encode())}
        if kind == "SEND":
            m["text"] = text
        return m

    def join(self) -> bool:
        self.sock = socket.create_connection((HOST, self.port), timeout=10)
        send_msg(self.sock, self._signed("JOIN"))
        rep = recv_msg(self.sock)
        if rep.get("type") != "JOIN_OK":
            self.log(f"[CLIENT_{self.id}] Join refused: {rep.get('reason')}")
            self.sock.close()
            return False
        self.holder = KeyHolder(rep["leaf"], self.leaf_key)
        self.holder.apply_blocks(rep["epoch"], rep["blocks"])
        self.holder.epoch = rep["epoch"]
        if rep["attach"]:
            self.log(f"[CLIENT_{self.id}] Attached to Group (epoch {rep['epoch']}).")
        else:
            self.log(f"[CLIENT_{self.id}] Joining Group... LKH Rekey Sent: "
                     f"{rep['rekey_blocks']} Encrypted Blocks.")
        self.sock.settimeout(None)
        threading.Thread(target=self._reader, daemon=True).start()
        return True

    def _reader(self) -> None:
        try:
            while True:
                msg = recv_msg(self.sock)
                t = msg.get("type")
                if t == "REKEY":
                    self._on_rekey(msg)
                elif t == "MCAST":
                    self._on_mcast(msg)
                else:
                    self.replies.put(msg)
        except (ConnectionError, OSError, ValueError):
            pass

    def _on_rekey(self, msg: dict) -> None:
        with self.cond:
            if msg["epoch"] <= self.holder.epoch:
                self.log(f"[CLIENT_{self.id}] Ignored stale/replayed Rekey Msg (epoch {msg['epoch']}).")
                return
            self.holder.apply_blocks(msg["epoch"], msg["blocks"])
            self.holder.epoch = msg["epoch"]
            r = self.holder.root()
            if r:
                self.log(f"[CLIENT_{self.id}] Received Rekey Msg -> Updated Path Keys to "
                         f"Root Key K_0_New.")
            self.cond.notify_all()

    def _on_mcast(self, msg: dict) -> None:
        with self.cond:
            pt = self.holder.decrypt_mcast(msg)
            if pt is not None:
                self.inbox.append((msg["sender"], pt.decode()))
                self.log(f"[CLIENT_{self.id}] Decrypted multicast from Client_{msg['sender']}: "
                         f"{pt.decode()!r}")
            self.cond.notify_all()

    def try_decrypt(self, mcast_msg: dict) -> Optional[str]:
        """Thử giải mã 1 bản tin multicast đã ghi lại (dùng cho kiểm tra secrecy)."""
        with self.cond:
            pt = self.holder.decrypt_mcast(mcast_msg)
            return None if pt is None else pt.decode()

    def _cmd(self, kind: str, text: str = "") -> dict:
        send_msg(self.sock, self._signed(kind, text))
        return self.replies.get(timeout=10)

    def leave(self) -> int:
        self.log(f"[CLIENT_{self.id}] Leaving Group... Executing Backward Secrecy Rekey.")
        rep = self._cmd("LEAVE")
        self.sock.close()
        return rep.get("rekey_blocks", -1)

    def send(self, text: str) -> Tuple[bool, str]:
        rep = self._cmd("SEND", text)
        return rep.get("type") == "SEND_OK", rep.get("reason", "")

    def wait_epoch(self, epoch: int, timeout: float = 5) -> bool:
        with self.cond:
            return self.cond.wait_for(lambda: self.holder.epoch >= epoch, timeout)

    def wait_inbox(self, n: int, timeout: float = 5) -> bool:
        with self.cond:
            return self.cond.wait_for(lambda: len(self.inbox) >= n, timeout)
