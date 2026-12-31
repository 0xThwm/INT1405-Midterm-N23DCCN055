#!/usr/bin/env python3
"""

Lab 09 - Secure RPC & KDC Authentication Proxy Simulator
========================================================

3 process qua TCP socket:   KDC Daemon  |  Client App (Alice)  |  Secure Resource Server (Bob)

Giao thức (Needham-Schroeder đối xứng, có sửa lỗi Denning-Sacco bằng thời hạn ticket):

 1. A -> KDC : "KDC_REQ", A, B, R_A
 2. KDC -> A : { R_A, B, K_AB, Ticket_B }_Ka            Ticket_B = { K_AB, A, hết_hạn }_Kb
 3. A -> B   : Ticket_B
 4. B -> A   : { R_B }_Kab                              (thử thách nonce của server)
 5. A -> B   : { R_B - 1 }_Kab                          (chứng minh A biết K_AB, chống replay ticket)
 6. B -> A   : { ready }_Kab
 Sau đó mỗi RPC: { method, args, nonce, timestamp }_Kab  -> server kiểm HMAC, thời gian, nonce.

Bảo mật kênh (encrypt-then-MAC):
  * Mã hóa AES-128-CBC, IV ngẫu nhiên mỗi message.
  * HMAC-SHA256 tính trên (nhãn_ngữ_cảnh || IV || ciphertext), kiểm TRƯỚC khi giải mã.
  * Hai khóa riêng (enc/mac) được dẫn xuất từ session key K_AB bằng HMAC -> không dùng 1 khóa cho 2 mục đích.
  * Nhãn ngữ cảnh (AAD) khác nhau cho từng loại message -> chặn tấn công phản xạ / dán chéo message.

Anti-replay: nonce 128-bit ngẫu nhiên + timestamp trong payload (được HMAC bảo vệ).
  Server từ chối nếu timestamp lệch quá cửa sổ W hoặc nonce đã thấy (bộ nhớ nonce dùng chung cho
  mọi kết nối cùng session key, nên replay sang kết nối mới cũng bị chặn).

AES: dùng thư viện `cryptography` nếu có; nếu không có thì dùng AES thuần Python kèm theo
(chỉ phục vụ học tập, KHÔNG constant-time).

Chạy:
    python3 main.py --demo
    python3 main.py --test
    python3 main.py --role kdc|server|client      # 3 terminal riêng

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

from aes import AES_BACKEND
from config import KDC_PORT, SERVER_PORT
from demo import demo, run_client, run_kdc, run_server
from test_secure_rpc import Tests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--role", choices=["kdc", "server", "client"])
    ap.add_argument("--kdc-port", type=int, default=KDC_PORT)
    ap.add_argument("--server-port", type=int, default=SERVER_PORT)
    a = ap.parse_args()
    print(f"[INFO] AES backend: {AES_BACKEND}")
    if a.role == "kdc":
        run_kdc(a.kdc_port); return 0
    if a.role == "server":
        run_server(a.server_port); return 0
    if a.role == "client":
        return run_client(a.kdc_port, a.server_port)
    if a.test:
        res = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
        return 0 if res.wasSuccessful() else 1
    return demo(a.kdc_port, a.server_port)


if __name__ == "__main__":
    sys.exit(main())
