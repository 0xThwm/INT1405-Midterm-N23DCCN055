# RUBRIC – Lecture 09 – Secure RPC & KDC Authentication Proxy Simulator

- Ngôn ngữ đề yêu cầu: Python, Java, or Go (Sockets + Crypto). Bài này dùng Python.
- Sản phẩm phải nộp: 3-process simulator code, encrypted/authenticated RPC trace log, security report.
- Bằng chứng: `kdc.py`, `client.py`, `server.py`, `crypto.py` · `logs/secure_rpc_trace.log` · `SECURITY_REPORT.md`
- Thang điểm: tối đa **10** (trọng số %, mỗi 10% = 1 điểm).

## 1. Tiêu chí (nguyên văn đề midterm)

| Tiêu chí | Trọng số | Điểm tối đa |
|---|---|---|
| KDC Handshake & Ticket Generation (35%): Implements Needham-Schroeder ticket granting sequence and session key K_AB. | 35% | 3.5 |
| AES Encryption & HMAC Channel Security (30%): Encrypts RPC payloads with AES-CBC and attaches HMAC-SHA256 integrity tags. | 30% | 3 |
| Nonce Replay Mitigation (25%): Enforces nonce verification to detect and reject replayed RPC packets. | 25% | 2.5 |
| Documentation & Code Structure (10%): Clean modular cryptographic code and security design report. | 10% | 1 |

## 2. Chấm tự động

```
python3 verify.py      # Windows: py verify.py
```

Cần Python 3.10+, không cần cài thư viện. Kết quả in PASS/FAIL, `TỔNG ĐIỂM x/10` và ghi `verify_result.json`. Exit code 0 khi đạt 10/10, ngược lại 1. Lần chạy ghi thêm `logs/verify_*.log`.
`verify.py` độc lập với `grade.py` (bộ kiểm tra cũ, thang 100).

## 3. Phiếu chấm chi tiết (dùng được cho chấm tay)

Mỗi dòng đúng bằng một kiểm tra trong `verify.py`; đạt thì cho đủ điểm, không đạt thì 0.

### A. KDC Handshake & Ticket Generation

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Needham-Schroeder đầy đủ qua 3 process, cấp K_AB, RPC chạy được | 2 |  |
| Ticket mã hóa bằng khóa Bob, gắn tên + hạn; Alice không mở được | 0.5 |  |
| Sai mật khẩu / ticket giả / có ticket nhưng không có K_AB đều bị chặn | 1 |  |
| **Cộng** | **3.5** |  |

**Cách chấm tay:** Ba terminal: `python3 main.py --role kdc`, `--role server`, `--role client`.
**Cần thấy:** Thấy Ticket_Bob, thử thách R_B, kênh được thiết lập giữa ba process.

### B. AES Encryption & HMAC Channel Security

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Payload trên đường truyền không lộ bản rõ (AES-CBC) | 1 |  |
| AES đúng vector FIPS-197, IV ngẫu nhiên | 0.5 |  |
| Lật bất kỳ byte nào -> HMAC-SHA256 phát hiện | 1 |  |
| Gói bị sửa gửi tới server thật bị từ chối | 0.5 |  |
| **Cộng** | **3** |  |

**Cách chấm tay:** Xem dòng `Wire:` trong trace; đọc `crypto.seal/unseal`.
**Cần thấy:** IV, bản mã AES-CBC, tag HMAC-SHA256; kiểm HMAC trước khi giải mã.

### C. Nonce Replay Mitigation

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Replay cùng kết nối bị phát hiện bằng nonce | 1 |  |
| Replay sang kết nối mới bị phát hiện | 1 |  |
| Gói quá hạn (timestamp cũ) bị từ chối | 0.5 |  |
| **Cộng** | **2.5** |  |

**Cách chấm tay:** `python3 main.py --demo`, DEMO 2 và 3.
**Cần thấy:** Gói phát lại (cùng kết nối và kết nối mới) bị `REPLAY DETECTED`.

### D. Documentation & Code Structure

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| SECURITY_REPORT.md: mô hình đe dọa, giao thức, giới hạn | 0.4 |  |
| Mã tách module (kdc / client / server / crypto) | 0.3 |  |
| Deliverable: trace RPC mã hóa + xác thực (nộp sẵn và chạy lại được) | 0.3 |  |
| **Cộng** | **1** |  |

**Cách chấm tay:** Đọc `SECURITY_REPORT.md`.
**Cần thấy:** Có mô hình đe dọa, giao thức, Denning-Sacco, giới hạn.

**TỔNG: ____ / 10**

## 4. Phần máy không chấm được
Với báo cáo và tài liệu, `verify.py` chỉ kiểm file có tồn tại, đủ độ dài và có các từ khóa. Nội dung đúng và rõ hay không phải do người đọc đánh giá. Các kiểm tra chức năng chỉ bao phủ những kịch bản liệt kê ở trên, không chứng minh mã đúng trong mọi trường hợp.
