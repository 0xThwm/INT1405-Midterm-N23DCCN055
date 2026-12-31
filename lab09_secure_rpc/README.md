# Chương 09 – Secure RPC & KDC Authentication Proxy Simulator

## Thông tin
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông cơ sở tại hành phố Hồ Chí Minh
- **Học phần:** INT1405 – Hệ thống Phân tán
- **Mã sinh viên:** N23DCCN055
- **Họ và tên:** Huỳnh Thị Hồng Thắm
- **Email trường:** n23dccn055@student.ptithcm.edu.vn

## Mô tả bài tập
Bài tập thuộc **chương 09**.

- **Ngôn ngữ / công nghệ theo đề:** Python, Java, or Go (Sockets + Crypto) (bài này dùng Python)
- **Kiến trúc và nhiệm vụ:** 3 socket processes (KDC Daemon, Client, Secure Server) using Needham-Schroeder tickets, AES-CBC, HMAC-SHA256, and Nonces.
- **Sản phẩm phải nộp:** 3-process simulator code, encrypted/authenticated RPC trace log, security report.
- **Rubric:**
    - KDC Handshake & Ticket Generation (35%): Implements Needham-Schroeder ticket granting sequence and session key K_AB.
    - AES Encryption & HMAC Channel Security (30%): Encrypts RPC payloads with AES-CBC and attaches HMAC-SHA256 integrity tags.
    - Nonce Replay Mitigation (25%): Enforces nonce verification to detect and reject replayed RPC packets.
    - Documentation & Code Structure (10%): Clean modular cryptographic code and security design report.

## Cài đặt
- Python 3.10 trở lên
- Chỉ cần thư viện chuẩn, không cần `pip install`

```
git clone https://github.com/0xThwm/INT1405-Midterm-N23DCCN055.git
cd INT1405-Midterm-N23DCCN055/lab09_secure_rpc
```

## Cách chạy
Lệnh dưới đây dành cho Windows; trên Linux/macOS thay `py` bằng `python3`.

```
py main.py --demo
py verify.py
py -m unittest -v
```

## Ảnh chụp chương trình đã chạy
![Chạy demo](images/demo.png)

![Chạy kiểm thử](images/test.png)

## Chi tiết kỹ thuật
> **Chấm midterm (thang 10):** `python3 verify.py` · phiếu chấm và cách chấm tay: [RUBRIC.md](RUBRIC.md)

```
python3 main.py --demo                       # KDC + Server là 2 process, client trong process chính
python3 main.py --test
python3 main.py --role kdc|server|client     # chạy 3 terminal riêng (cổng 9301 / 9302)
```
Dùng `cryptography` nếu có, nếu không có thì tự động dùng AES thuần Python (`aes.py`, chỉ để học, không constant-time).

### Chạy chấm tự động (dành cho AI / giảng viên)

Chỉ cần **1 lệnh**, chạy trong thư mục này (chỉ cần Python 3.10+, không cần cài thêm gì):

| Hệ điều hành | Lệnh |
|---|---|
| Windows (PowerShell/CMD) | `py grade.py`  hoặc  `.\run_grader.bat` |
| Linux / macOS | `python3 grade.py`  hoặc  `./run_grader.sh` |

- Script tự mở server/node ở cổng trống, tự chạy `main.py --demo` và test, rồi tự tắt; mất khoảng 5–60 giây.
- Kết quả: các dòng `[PASS]/[FAIL] <tiêu chí> :: <mô tả> (+điểm/tối đa)`, dòng cuối `TOTAL SCORE: X/100`.
- Điểm chi tiết từng tiêu chí được ghi vào `grade_result.json` (`criteria[].name/max/score/checks`, `total`).
- Exit code luôn là 0; không cần sửa file nào trước khi chạy.

| File | Vai trò |
|---|---|
| `config.py` | Cổng, cửa sổ replay, thời hạn ticket, bí mật mẫu (chỉ cho lab) |
| `errors.py` | `AuthError`, `RPCError` |
| `aes.py` | AES-128-CBC (thư viện hoặc fallback) |
| `crypto.py` | `seal/unseal`: AES-CBC + HMAC-SHA256 encrypt-then-MAC, khóa enc/mac tách biệt, nhãn ngữ cảnh (AAD) |
| `wire.py` | Framing 4 byte độ dài + JSON, TCP server helper |
| `kdc.py` | KDC: cấp K_AB và Ticket_B có thời hạn |
| `server.py` | Kiểm ticket, thử thách R_B, RPC + chống replay (nonce + timestamp) |
| `client.py` | Xin ticket, handshake, gọi RPC |
| `demo.py` | Các role và 5 kịch bản tấn công |
| `test_secure_rpc.py` | 7 unit test (gồm vector FIPS-197, bài RSA/DH) |

**Giao thức.** Needham-Schroeder đối xứng + thời hạn ticket (sửa lỗi Denning-Sacco) + thử thách nonce R_B.
Mỗi RPC mang nonce 128-bit và timestamp (nằm trong phần được HMAC); server từ chối nonce đã thấy hoặc timestamp lệch quá cửa sổ,
cache nonce dùng chung cho mọi kết nối cùng session key.

**Giới hạn.** Bí mật dài hạn hardcode (chỉ cho lab); nonce cache nằm trong RAM.
