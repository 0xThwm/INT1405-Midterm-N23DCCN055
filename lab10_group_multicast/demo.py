"""Demo kịch bản đầy đủ và bảng scaling."""

from __future__ import annotations

import datetime as dt
import hashlib

from group_client import GroupClient
from key_server import KeyServer, serve
from lkh_tree import LKHTree


# --------------------------------------------------------------------------- #
# Demo
# --------------------------------------------------------------------------- #
def scaling_table() -> None:
    print("\n" + "=" * 70 + "\nSCALING: chi phí rekey khi 1 thành viên rời nhóm\n" + "=" * 70)
    print(f"{'N':>6} {'h':>3} {'LKH blocks (2h-1)':>18} {'d*h':>5} {'flat (N-1)':>11} {'giảm':>7}")
    for n in (8, 16, 64, 256, 1024):
        t = LKHTree(n, lambda m: hashlib.sha256(str(m).encode()).digest())
        t.bootstrap(list(range(1, n + 1)))
        blocks = len(t.leave(1)["blocks"])
        print(f"{n:>6} {t.h:>3} {blocks:>18} {2 * t.h:>5} {n - 1:>11} "
              f"{100 * (1 - blocks / (n - 1)):>6.1f}%")


def demo(port: int) -> int:
    roles = {1: "Publisher", 2: "Publisher", 3: "Subscriber", 4: "Subscriber", 5: "Subscriber",
             6: "Subscriber", 7: "Subscriber", 8: "Subscriber"}
    srv = KeyServer(8, roles)
    srv.clock = lambda: dt.time(10, 0)
    srv.bootstrap([1, 2, 4, 5, 6, 7, 8])
    tcp = serve(srv, port)
    rc = 0
    try:
        clients = {i: GroupClient(i, port, verbose=(i in (1, 3, 7))) for i in roles}
        for i in (1, 2, 4, 5, 6, 7, 8):
            assert clients[i].join()
        c1, c3, c7 = clients[1], clients[3], clients[7]

        print("\n--- 1) Multicast trước khi Client_3 vào (M0) ---")
        assert c1.send("M0: ngân sách quý 1")[0]
        m0 = srv.wire[-1]
        for i in (2, 4, 5, 6, 7, 8):
            clients[i].wait_inbox(1)

        print("\n--- 2) Client_3 JOIN ---")
        assert c3.join()
        for i in (1, 2, 4, 5, 6, 7, 8):
            clients[i].wait_epoch(1)
        ok = c3.try_decrypt(m0) is None
        print(f"[VERIFY] Client_3 (mới vào) không giải mã được M0 cũ: {'OK' if ok else 'FAIL'}")
        rc |= not ok

        print("\n--- 3) Multicast sau khi join (M1) ---")
        assert c1.send("M1: họp lúc 14:00")[0]
        for i in (2, 3, 4, 5, 6, 7, 8):
            clients[i].wait_inbox(1 if i == 3 else 2)

        print("\n--- 4) Client_7 LEAVE ---")
        n_blocks = c7.leave()
        for i in (1, 2, 3, 4, 5, 6, 8):
            clients[i].wait_epoch(2)
        print("\n--- 5) Multicast sau khi Client_7 rời (M2) ---")
        assert c1.send("M2: bí mật sau khi 7 rời")[0]
        m2 = srv.wire[-1]
        for i in (2, 3, 4, 5, 6, 8):
            clients[i].wait_inbox(3 if i != 3 else 2)
        ok = c7.try_decrypt(m2) is None
        print(f"[VERIFY] Client_7 (đã rời) không giải mã được M2: {'OK' if ok else 'FAIL'} "
              f"(rekey {n_blocks} blocks)")
        rc |= not ok
        ok = all(clients[i].try_decrypt(m2) == "M2: bí mật sau khi 7 rời"
                 for i in (1, 2, 3, 4, 5, 6, 8))
        print(f"[VERIFY] 7 thành viên còn lại đều giải mã được M2: {'OK' if ok else 'FAIL'}")
        rc |= not ok

        print("\n--- 6) ABAC ---")
        ok_s, why = clients[5].send("subscriber cố gửi")
        print(f"[VERIFY] Subscriber bị chặn: {'OK' if not ok_s else 'FAIL'}")
        rc |= ok_s
        srv.clock = lambda: dt.time(22, 0)
        ok_s, why = c1.send("publisher ngoài giờ")
        print(f"[VERIFY] Publisher lúc 22:00 bị chặn: {'OK' if not ok_s else 'FAIL'}")
        rc |= ok_s
        srv.clock = lambda: dt.time(18, 0)
        ok_s, _ = c1.send("publisher đúng 18:00")
        print(f"[VERIFY] Publisher lúc 18:00 (biên, inclusive) được phép: {'OK' if ok_s else 'FAIL'}")
        rc |= not ok_s
    finally:
        tcp.shutdown()
    scaling_table()
    return int(rc)
