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

from config import BASE_PORT
from demo import demo
from node import run_node


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--node", type=int, help="chạy 1 tiến trình Pk (1..5)")
    ap.add_argument("--base-port", type=int, default=BASE_PORT)
    a = ap.parse_args()
    if a.node:
        run_node(a.node, a.base_port)
        return 0
    if a.test:
        import test_leader_election as t
        r = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(t.Tests))
        return 0 if r.wasSuccessful() else 1
    return demo(a.base_port)


if __name__ == "__main__":
    sys.exit(main())
