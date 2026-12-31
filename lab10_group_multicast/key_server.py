from __future__ import annotations

import datetime as dt
import hmac
import socket
import socketserver
import threading
from typing import Callable, Dict, List, Optional, Tuple

from abac import ABACPolicy, Request, default_policy
from config import HOST
from crypto import leaf_key_from_secret, make_mac
from key_holder import encrypt_mcast
from lkh_tree import GroupFullError, LKHTree
from wire import log, recv_msg, send_msg


# --------------------------------------------------------------------------- #
# Key Server
# --------------------------------------------------------------------------- #
class KeyServer:
    def __init__(self, capacity: int, roles: Dict[int, str],
                 policy: Optional[ABACPolicy] = None,
                 secret_fn: Optional[Callable[[int], bytes]] = None, verbose: bool = True):
        self.roles = roles
        self._secret = secret_fn or (lambda i: f"member-{i}-secret".encode())
        self.tree = LKHTree(capacity, lambda m: leaf_key_from_secret(self._secret(m)))
        self.policy = policy or default_policy()
        self.clock: Callable[[], dt.time] = lambda: dt.datetime.now().time()
        self.verbose = verbose
        self.conns: Dict[int, Tuple[socket.socket, threading.Lock]] = {}
        self.lock = threading.Lock()
        self.seen: set = set()
        self.seen_lock = threading.Lock()
        self.wire: List[dict] = []                        # mọi MCAST/REKEY đã phát (mô hình kẻ nghe lén)

    def log(self, m: str) -> None:
        if self.verbose:
            log(m)

    def bootstrap(self, members: List[int]) -> None:
        self.tree.bootstrap(members)
        self.log(f"[KEY_SERVER] LKH Binary Tree Initialized (N={self.tree.cap} Members, "
                 f"Height h={self.tree.h}).")
        self.log(f"[KEY_SERVER] {len(members)} of {self.tree.cap} leaf slots occupied at start.")

    # -- xác thực lệnh ----------------------------------------------------------
    def _auth(self, msg: dict) -> bool:
        mid = msg.get("id")
        if not isinstance(mid, int) or mid not in self.roles:
            return False
        payload = str(msg.get("text", "")).encode() if msg.get("type") == "SEND" else b""
        exp = make_mac(leaf_key_from_secret(self._secret(mid)), str(msg.get("type")),
                       mid, str(msg.get("nonce")), payload)
        if not hmac.compare_digest(exp, str(msg.get("mac", ""))):
            return False
        with self.seen_lock:
            k = (mid, msg.get("nonce"))
            if k in self.seen:
                return False                              # replay lệnh
            self.seen.add(k)
        return True

    def _broadcast(self, msg: dict, exclude: Optional[int] = None) -> None:
        self.wire.append(msg)
        for mid, (s, l) in list(self.conns.items()):
            if mid == exclude:
                continue
            try:
                with l:
                    send_msg(s, msg)
            except OSError:
                self.conns.pop(mid, None)

    # -- xử lý 1 kết nối -------------------------------------------------------
    def handle(self, sock: socket.socket) -> None:
        sl, member = threading.Lock(), None
        try:
            while True:
                msg = recv_msg(sock)
                kind = msg.get("type")
                if not self._auth(msg):
                    with sl:
                        send_msg(sock, {"type": "ERROR", "reason": "xác thực thất bại/replay"})
                    if member is None:
                        return
                    continue
                mid = msg["id"]
                with self.lock:
                    if kind == "JOIN" and member is None:
                        member = self._do_join(mid, sock, sl)
                        if member is None:
                            return
                    elif kind == "LEAVE" and member == mid:
                        self._do_leave(mid, sock, sl)
                        member = None
                        return
                    elif kind == "SEND" and member == mid:
                        self._do_send(mid, msg.get("text", ""), sock, sl)
                    else:
                        with sl:
                            send_msg(sock, {"type": "ERROR", "reason": "lệnh không hợp lệ"})
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            with self.lock:
                if member is not None and self.conns.get(member, (None,))[0] is sock:
                    del self.conns[member]
                    self.log(f"[KEY_SERVER] Client_{member} disconnected "
                             f"(vẫn là thành viên tới khi LEAVE).")

    def _do_join(self, mid: int, sock, sl) -> Optional[int]:
        if mid in self.conns:
            with sl:
                send_msg(sock, {"type": "ERROR", "reason": "đã kết nối"})
            return None
        t = self.tree
        if mid in t.leaf_of:                              # thành viên bootstrap gắn kết nối: không rekey
            reply = {"type": "JOIN_OK", "epoch": t.epoch, "leaf": t.leaf_of[mid],
                     "blocks": t.path_blocks(mid), "rekey_blocks": 0, "attach": True}
            with sl:
                send_msg(sock, reply)
        else:
            try:
                res = t.join(mid)
            except GroupFullError as e:
                with sl:
                    send_msg(sock, {"type": "ERROR", "reason": str(e)})
                return None
            with sl:
                send_msg(sock, {"type": "JOIN_OK", "epoch": res["epoch"], "leaf": res["leaf"],
                                "blocks": res["unicast"], "rekey_blocks": len(res["broadcast"]),
                                "attach": False})
            self._broadcast({"type": "REKEY", "msg_type": "JOIN",
                             "rekey_node_id": res["rekey_node"], "epoch": res["epoch"],
                             "blocks": res["broadcast"]})
            self.log(f"[KEY_SERVER] Join Client_{mid}: {len(res['broadcast'])} broadcast blocks "
                     f"+ {len(res['unicast'])} unicast blocks (leaf key).")
        self.conns[mid] = (sock, sl)
        return mid

    def _do_leave(self, mid: int, sock, sl) -> None:
        res = self.tree.leave(mid)
        self.conns.pop(mid, None)
        n = len(res["blocks"])
        self._broadcast({"type": "REKEY", "msg_type": "LEAVE",
                         "rekey_node_id": res["rekey_node"], "epoch": res["epoch"],
                         "blocks": res["blocks"]})
        h = self.tree.h
        self.log(f"[KEY_SERVER] Generated {n} Rekey Blocks (d*h = 2*{h}; exact count 2h-1 = {2 * h - 1}, "
                 f"d*h = {2 * h} is the upper bound). Revoked Client_{mid}.")
        with sl:
            send_msg(sock, {"type": "LEAVE_OK", "rekey_blocks": n})

    def _do_send(self, mid: int, text: str, sock, sl) -> None:
        req = Request({"id": mid, "role": self.roles.get(mid)}, "multicast", self.clock())
        ok, why = self.policy.evaluate(req)
        if not ok:
            self.log(f"[ABAC_ENGINE] Policy Evaluation DENIED for Client_{mid} "
                     f"(role={req.subject['role']}, time={req.time.strftime('%H:%M')}): {why} "
                     f"-> Multicast Blocked.")
            with sl:
                send_msg(sock, {"type": "SEND_DENIED", "reason": why})
            return
        if self.tree.root() is None:
            with sl:
                send_msg(sock, {"type": "ERROR", "reason": "nhóm rỗng"})
            return
        self.log(f"[ABAC_ENGINE] Pre-dispatch check ALLOW for Client_{mid} (role={req.subject['role']}, "
                 f"action={req.action}, time={req.time.strftime('%H:%M')}) -> proceed to encrypt.")
        m = encrypt_mcast(self.tree, mid, text)
        self.log("[KEY_SERVER] Multicast Dispatch: AES-256 Payload Encrypted under Root Key K_0.")
        self.log("[ABAC_ENGINE] Policy Evaluation PASSED -> Multicast Delivered.")
        self._broadcast(m)
        with sl:
            send_msg(sock, {"type": "SEND_OK"})


class _TCP(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(server: KeyServer, port: int) -> _TCP:
    class H(socketserver.BaseRequestHandler):
        def handle(self):
            server.handle(self.request)
    srv = _TCP((HOST, port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
