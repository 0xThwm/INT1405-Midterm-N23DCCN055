from __future__ import annotations

import sys
import time
from typing import List

from config import HOST
from group_client import GroupClient
from key_server import KeyServer, serve
from wire import log


def run_server_role(port: int, capacity: int, init: List[int]) -> None:
    roles = {i: ("Publisher" if i <= 2 else "Subscriber") for i in range(1, capacity + 1)}
    srv = KeyServer(capacity, roles)
    srv.bootstrap(init)
    tcp = serve(srv, port)
    log(f"[KEY_SERVER] Listening on {HOST}:{port} (Ctrl+C để thoát)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        tcp.shutdown()


def run_client_role(port: int, member: int) -> None:
    c = GroupClient(member, port)
    if not c.join():
        return
    for line in sys.stdin:
        line = line.strip()
        if line.startswith("send "):
            ok, why = c.send(line[5:])
            log(f"[CLIENT_{member}] send -> {'OK' if ok else 'DENIED: ' + why}")
        elif line == "leave":
            log(f"[CLIENT_{member}] left ({c.leave()} blocks)")
            return
    time.sleep(1)
