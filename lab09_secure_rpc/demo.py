"""Chạy các role và demo 5 kịch bản tấn công."""

from __future__ import annotations

import multiprocessing as mp
import os
import socket
import time
from typing import Dict

from client import SecureClient
from config import DEFAULT_SECRETS, HOST
from crypto import b64e, long_term_key
from kdc import KDC
from server import SecureServer
from wire import make_server, recv_msg, send_msg


# --------------------------------------------------------------------------- #
# Chạy các role / demo
# --------------------------------------------------------------------------- #
def keys_from_secrets(secrets_map=DEFAULT_SECRETS) -> Dict[str, bytes]:
    return {n: long_term_key(n, s) for n, s in secrets_map.items()}


def run_kdc(port: int) -> None:
    kdc = KDC(keys_from_secrets())
    srv = make_server(port, kdc.handle)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def run_server(port: int) -> None:
    sv = SecureServer("Bob", long_term_key("Bob", DEFAULT_SECRETS["Bob"]))
    srv = make_server(port, sv.handle)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def _wait_port(port: int, timeout: float = 10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            socket.create_connection((HOST, port), timeout=0.3).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def run_client(kdc_port: int, server_port: int) -> int:
    c = SecureClient("Alice", long_term_key("Alice", DEFAULT_SECRETS["Alice"]),
                     kdc_port, server_port)
    c.connect("Bob")
    c.call("Write", "Balance", 500)
    assert c.call("Read", "Balance") == 500
    return 0


def demo(kdc_port: int, server_port: int) -> int:
    procs = [mp.Process(target=run_kdc, args=(kdc_port,), daemon=True),
             mp.Process(target=run_server, args=(server_port,), daemon=True)]
    for p in procs:
        p.start()
    if not (_wait_port(kdc_port) and _wait_port(server_port)):
        print("Không khởi động được KDC/Server (kiểm tra cổng).")
        return 1
    rc = 0
    try:
        print("=" * 70 + "\nDEMO 1: Needham-Schroeder + Secure RPC\n" + "=" * 70)
        alice = SecureClient("Alice", long_term_key("Alice", DEFAULT_SECRETS["Alice"]),
                             kdc_port, server_port)
        alice.connect("Bob")
        alice.call("Write", "Balance", 500)
        print(f"[CLIENT] Read('Balance') -> {alice.call('Read', 'Balance')}")
        captured = alice.last_frame                       # kẻ nghe lén bắt được gói này

        print("\n" + "=" * 70 + "\nDEMO 2: Replay cùng kết nối\n" + "=" * 70)
        print("[ATTACKER] Replaying captured RPC packet (same connection)...")
        alice.sock.sendall(captured)
        r = recv_msg(alice.sock)
        print(f"[ATTACKER] Server reply: {r}")
        rc |= r.get("type") != "ERROR"

        print("\n" + "=" * 70 + "\nDEMO 3: Replay sang kết nối/phiên mới\n" + "=" * 70)
        alice.connect("Bob")                              # handshake mới, cùng ticket & K_AB
        print("[ATTACKER] Replaying captured RPC packet (new authenticated connection)...")
        alice.sock.sendall(captured)
        r = recv_msg(alice.sock)
        print(f"[ATTACKER] Server reply: {r}")
        rc |= r.get("type") != "ERROR"

        print("\n" + "=" * 70 + "\nDEMO 4: Sửa gói tin (tamper)\n" + "=" * 70)
        alice.call("Write", "Balance", 600)
        tampered = bytearray(alice.last_frame)
        tampered[-20] ^= 0x01                             # lật 1 bit trong ciphertext/MAC
        print("[ATTACKER] Flipping 1 bit in an RPC packet...")
        alice.sock.sendall(bytes(tampered))
        r = recv_msg(alice.sock)
        print(f"[ATTACKER] Server reply: {r}")
        rc |= r.get("type") != "ERROR"

        print("\n" + "=" * 70 + "\nDEMO 5: Ticket giả / không có K_AB\n" + "=" * 70)
        s = socket.create_connection((HOST, server_port), timeout=5)
        send_msg(s, {"type": "HELLO", "ticket": b64e(os.urandom(100))})
        r = recv_msg(s); s.close()
        print(f"[ATTACKER] Forged ticket -> {r}")
        rc |= r.get("type") != "ERROR"

        s = socket.create_connection((HOST, server_port), timeout=5)
        send_msg(s, {"type": "HELLO", "ticket": b64e(alice.ticket)})   # ticket bắt được
        recv_msg(s)                                                     # CHALLENGE
        send_msg(s, {"type": "RESPONSE", "blob": b64e(os.urandom(80))}) # không biết K_AB
        r = recv_msg(s); s.close()
        print(f"[ATTACKER] Replayed ticket, wrong challenge answer -> {r}")
        rc |= r.get("type") != "ERROR"
        alice.close()
        print("\n[SYSTEM] " + ("Tất cả tấn công đều bị chặn." if rc == 0 else "CÓ LỖI BẢO MẬT!"))
    finally:
        for p in procs:
            p.terminate()
    return int(rc)
