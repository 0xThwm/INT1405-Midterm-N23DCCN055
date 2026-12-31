"""Điểm vào Lab 11: chạy server, demo, xuất OpenAPI YAML, chạy test."""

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
import time
import unittest

import config
import openapi_spec
import server
from app import Api
from demo import demo


def main() -> int:
    ap = argparse.ArgumentParser(description="RESTful Order Service + OpenAPI")
    ap.add_argument("--serve", action="store_true", help="chạy server (Ctrl+C để dừng)")
    ap.add_argument("--demo", action="store_true", help="chạy kịch bản demo đầy đủ")
    ap.add_argument("--export-spec", nargs="?", const="openapi.yaml", metavar="FILE", help="ghi đặc tả OpenAPI 3.0 YAML")
    ap.add_argument("--test", action="store_true", help="chạy unit test")
    ap.add_argument("--port", type=int, default=None)
    a = ap.parse_args()
    if a.export_spec:
        print(f"[OPENAPI] Đã ghi {openapi_spec.export(a.export_spec)}")
        return 0
    if a.test:
        import test_rest_orders
        r = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_rest_orders))
        return 0 if r.wasSuccessful() else 1
    if a.serve:
        srv, _api, base = server.start(Api(), port=a.port if a.port is not None else config.PORT)
        print(f"[SERVER] Listening on {base}{config.API_PREFIX}  (users: alice/bob/admin)")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            srv.shutdown()
        return 0
    return demo(a.port or 0)


if __name__ == "__main__":
    sys.exit(main())
