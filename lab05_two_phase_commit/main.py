#!/usr/bin/env python3
"""
Lab 05 - Two-Phase Commit (2PC) Simulator (Lecture 05)

1 Coordinator + 3 Participant (socket servers), Stable Storage = Write-Ahead Log ghi đồng bộ (fsync).
Failure injection: Participant vote ABORT (xung đột khóa) và reboot + phục hồi từ log.

Chạy:
    python3 main.py --demo       # 4 process, cổng 9600-9603, WAL trong thư mục tạm
    python3 main.py --test       # hoặc: python3 -m unittest discover
    python3 main.py --role coordinator|participant [--id 1..3] --wal-dir ./wal    # chạy tay từng process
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
import os
import sys
import unittest

from config import COORD_PORT, PARTICIPANT_BASE
from coordinator import run_coordinator
from demo import demo
from participant import run_participant


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--role", choices=["coordinator", "participant"])
    ap.add_argument("--id", type=int, default=1)
    ap.add_argument("--wal-dir", default="./wal")
    ap.add_argument("--keep-wal", metavar="DIR", help="giữ file WAL của demo trong DIR")
    ap.add_argument("--base-port", type=int, default=PARTICIPANT_BASE)
    a = ap.parse_args()
    if a.role == "coordinator":
        run_coordinator(os.path.join(a.wal_dir, "coord.wal"), a.base_port, a.base_port)
        return 0
    if a.role == "participant":
        run_participant(a.id, os.path.join(a.wal_dir, f"p{a.id}.wal"), a.base_port, a.base_port)
        return 0
    if a.test:
        import test_two_phase_commit as t
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in t.Tests.suites)
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    return demo(a.base_port, a.keep_wal)


if __name__ == "__main__":
    sys.exit(main())
