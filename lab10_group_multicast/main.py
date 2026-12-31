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

from config import PORT
from demo import demo
from roles import run_client_role, run_server_role
from test_group_multicast import Tests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--role", choices=["server", "client"])
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--capacity", type=int, default=8)
    ap.add_argument("--init", default="1,2,4,5,6,7,8")
    ap.add_argument("--id", type=int, default=1)
    a = ap.parse_args()
    if a.role == "server":
        run_server_role(a.port, a.capacity, [int(x) for x in a.init.split(",") if x])
        return 0
    if a.role == "client":
        run_client_role(a.port, a.id)
        return 0
    if a.test:
        r = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
        return 0 if r.wasSuccessful() else 1
    return demo(a.port)


if __name__ == "__main__":
    sys.exit(main())
