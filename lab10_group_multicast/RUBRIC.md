# RUBRIC – Lecture 10 – Secure Group Multicast & ABAC Policy Simulator

- Ngôn ngữ đề yêu cầu: Python, Java, or Go (Sockets + AES-GCM). Bài này dùng Python.
- Sản phẩm phải nộp: Key Server & client code, forward/backward secrecy verification trace, design report.
- Bằng chứng: `lkh_tree.py`, `key_server.py`, `group_client.py`, `abac.py` · `logs/secrecy_trace.log` · `DESIGN_REPORT.md`
- Thang điểm: tối đa **10** (trọng số %, mỗi 10% = 1 điểm).

## 1. Tiêu chí (nguyên văn đề midterm)

| Tiêu chí | Trọng số | Điểm tối đa |
|---|---|---|
| LKH Binary Tree & Rekeying Logic (35%): Implements O(log N) Join (Forward Secrecy) and Leave (Backward Secrecy) rekeying. | 35% | 3.5 |
| AES Multicast Encryption & Decryption (30%): Encrypts multicast payloads using AES-256-GCM with active root group key. | 30% | 3 |
| ABAC Policy Engine Evaluation (25%): Enforces Subject, Action, and Time attributes before dispatching messages. | 25% | 2.5 |
| Code Structure & Design Report (10%): Clean socket/tree implementation and verification checklist report. | 10% | 1 |

## 2. Chấm tự động

```
python3 verify.py      # Windows: py verify.py
```

Cần Python 3.10+, không cần cài thư viện. Kết quả in PASS/FAIL, `TỔNG ĐIỂM x/10` và ghi `verify_result.json`. Exit code 0 khi đạt 10/10, ngược lại 1. Lần chạy ghi thêm `logs/verify_*.log`.
`verify.py` độc lập với `grade.py` (bộ kiểm tra cũ, thang 100).

## 3. Phiếu chấm chi tiết (dùng được cho chấm tay)

Mỗi dòng đúng bằng một kiểm tra trong `verify.py`; đạt thì cho đủ điểm, không đạt thì 0.

### A. LKH Binary Tree & Rekeying Logic

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| JOIN: rekey <= h khối, người mới không đọc được tin cũ | 1 |  |
| LEAVE: người rời (dù bắt được mọi khối rekey) không đọc được tin mới | 1 |  |
| 100 lượt join/leave ngẫu nhiên vẫn đồng bộ và an toàn | 0.75 |  |
| Chi phí leave = 2h-1 khối (O(log N)) với N = 8, 64, 1024 | 0.75 |  |
| **Cộng** | **3.5** |  |

**Cách chấm tay:** `python3 main.py --demo`, bước 2, 4 và bảng scaling.
**Cần thấy:** Join 3 khối, leave 5 khối (N=8); chi phí tăng theo log N. Người mới không đọc M0, người rời không đọc M2. Về tên gọi forward/backward, xem báo cáo mục 3.

### B. AES Multicast Encryption & Decryption

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| 8 client qua socket giải mã đúng, trên dây chỉ có bản mã AES-256-GCM | 1.5 |  |
| Sửa bản mã hoặc đổi người gửi -> GCM từ chối | 0.75 |  |
| Client đã LEAVE (socket thật) không giải mã được multicast sau đó | 0.75 |  |
| **Cộng** | **3** |  |

**Cách chấm tay:** Đọc `key_holder.encrypt_mcast`.
**Cần thấy:** AES-256-GCM dưới khóa gốc hiện hành, AAD gồm epoch, version, người gửi.

### C. ABAC Policy Engine Evaluation

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Bảng quyết định Subject / Action / Time, gồm biên 08:00 và 18:00 | 1.25 |  |
| Policy được kiểm TRƯỚC khi phát: bị từ chối thì không có gói nào | 1.25 |  |
| **Cộng** | **2.5** |  |

**Cách chấm tay:** Demo bước 6; đọc `abac.py`, `key_server._do_send`.
**Cần thấy:** Sai role hoặc ngoài 08:00–18:00 bị chặn trước khi phát.

### D. Code Structure & Design Report

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| DESIGN_REPORT.md có checklist xác minh forward/backward secrecy | 0.4 |  |
| Mã tách module (cây khóa / server / client / policy) | 0.3 |  |
| Deliverable: trace forward/backward secrecy (nộp sẵn và chạy lại được) | 0.3 |  |
| **Cộng** | **1** |  |

**Cách chấm tay:** Đọc `DESIGN_REPORT.md` mục 6.
**Cần thấy:** Có checklist xác minh, tái hiện được.

**TỔNG: ____ / 10**

## 4. Phần máy không chấm được
Với báo cáo và tài liệu, `verify.py` chỉ kiểm file có tồn tại, đủ độ dài và có các từ khóa. Nội dung đúng và rõ hay không phải do người đọc đánh giá. Các kiểm tra chức năng chỉ bao phủ những kịch bản liệt kê ở trên, không chứng minh mã đúng trong mọi trường hợp.
