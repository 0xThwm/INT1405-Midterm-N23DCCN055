#!/usr/bin/env python3
"""

Lab 08 - Distributed Gossip Protocol & Quorum Key-Value Store Simulator
=======================================================================

* 5 replica (S1..S5) chạy trong 5 PROCESS riêng, giao tiếp qua TCP (localhost).
* Gifford weighted voting: cấu hình (N, NR, NW) kiểm tra
      Luật 1:  NR + NW > N     (read quorum luôn giao write quorum)
      Luật 2:  NW > N/2        (hai write quorum luôn giao nhau -> không có 2 write "song song")
* Anti-entropy kiểu PUSH-PULL: mỗi 2 giây mỗi replica chọn ngẫu nhiên 1 peer,
  gửi trạng thái của mình (push) và nhận lại các entry mới hơn của peer (pull).
* Death certificate (tombstone): xóa = ghi bản ghi {is_tombstone: True, version+1}
  và để nó lan truyền như dữ liệu bình thường -> không bị "hồi sinh" (erasure paradox).

Cấu trúc bộ nhớ mỗi replica:  key -> {value, version_number, is_tombstone}

Giao thức (JSON, mỗi dòng 1 message, 1 request / 1 kết nối TCP):
    {"op":"VERSION","key":k}                    -> {"ok":true,"version":v}
    {"op":"PUT","key":k,"value":x,"version":v,"tombstone":b}
                                                -> {"ok":true,"applied":bool,"version":v}
    {"op":"GET","key":k}                        -> {"ok":true,"found":bool,"entry":{...}}
    {"op":"GOSSIP","state":{...}}               -> {"ok":true,"state":{entries peer có mới hơn}}
    {"op":"DUMP"}                               -> {"ok":true,"state":{...}}   (debug/giám sát)

Chạy:
    python3 main.py --demo            # demo đầy đủ (5 process)
    python3 main.py --test            # unit test (không cần mạng)
    python3 main.py --replica 1       # chạy tay 1 replica (S1)

"""

from __future__ import annotations
# --- Windows: ep UTF-8 cho console (tranh UnicodeEncodeError voi tieng Viet/cp1252) ---
import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
# ----------------------------------------------------------------------------------------

import argparse
import sys
import unittest

from client import QuorumClient, QuorumError
from config import BASE_PORT, GOSSIP_INTERVAL
from store import validate_quorum
from demo import demo
from node import run_replica
from test_gossip_quorum import Tests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--replica", type=int, help="chạy 1 replica (1..5)")
    ap.add_argument("--base-port", type=int, default=BASE_PORT)
    ap.add_argument("--gossip-interval", type=float, default=GOSSIP_INTERVAL)
    ap.add_argument("--put", nargs=2, metavar=("KEY", "VALUE"), help="ghi theo quorum (cần replica đang chạy)")
    ap.add_argument("--get", metavar="KEY")
    ap.add_argument("--delete", metavar="KEY")
    ap.add_argument("--nr", type=int, default=3, help="read quorum NR")
    ap.add_argument("--nw", type=int, default=3, help="write quorum NW")
    args = ap.parse_args()
    if args.put or args.get or args.delete:
        client = QuorumClient(base_port=args.base_port)
        try:
            validate_quorum(client.n, args.nr, args.nw)
            if args.put:
                client.write(args.put[0], args.put[1], nw=args.nw, nr=args.nr)
            elif args.delete:
                client.delete(args.delete, nw=args.nw, nr=args.nr)
            else:
                client.read(args.get, nr=args.nr, nw=args.nw)
        except (ValueError, QuorumError) as exc:
            print(f"[SYSTEM] {exc}")
            return 1
        return 0
    if args.replica:
        run_replica(args.replica, args.base_port, args.gossip_interval, False)
        return 0
    if args.test:
        res = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
        return 0 if res.wasSuccessful() else 1
    return demo(args.base_port, args.gossip_interval)


if __name__ == "__main__":
    sys.exit(main())
