# RUBRIC – Lecture 05 – Two-Phase Commit (2PC) Simulator

- Ngôn ngữ đề yêu cầu: Python, Java, or Go (Sockets + WAL). Bài này dùng Python.
- Sản phẩm phải nộp: Coordinator & participant code, WAL log files, failure injection trace, design report.
- Bằng chứng: `coordinator.py`, `participant.py`, `wal.py` · `logs/wal/*.wal`, `logs/failure_injection_trace.log` · `DESIGN_REPORT.md`
- Thang điểm: tối đa **10** (trọng số %, mỗi 10% = 1 điểm).

## 1. Tiêu chí (nguyên văn đề midterm)

| Tiêu chí | Trọng số | Điểm tối đa |
|---|---|---|
| 2PC Protocol & State Machines (40%): Correct VOTE_REQUEST, GLOBAL_COMMIT, and GLOBAL_ABORT state transitions. | 40% | 4 |
| Stable Storage Write-Ahead Logging (30%): Synchronous append of state transitions to local WAL files before sending. | 30% | 3 |
| Failure Injection & Log Recovery Test (20%): Simulates participant VOTE_ABORT and crash/reboot WAL recovery. | 20% | 2 |
| Design Report & Documentation (10%): Well-structured documentation explaining blocking limits and recovery. | 10% | 1 |

## 2. Chấm tự động

```
python3 verify.py      # Windows: py verify.py
```

Cần Python 3.10+, không cần cài thư viện. Kết quả in PASS/FAIL, `TỔNG ĐIỂM x/10` và ghi `verify_result.json`. Exit code 0 khi đạt 10/10, ngược lại 1. Lần chạy ghi thêm `logs/verify_*.log`.
`verify.py` độc lập với `grade.py` (bộ kiểm tra cũ, thang 100).

## 3. Phiếu chấm chi tiết (dùng được cho chấm tay)

Mỗi dòng đúng bằng một kiểm tra trong `verify.py`; đạt thì cho đủ điểm, không đạt thì 0.

### A. 2PC Protocol & State Machines

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Tất cả VOTE_COMMIT -> GLOBAL_COMMIT, dữ liệu được áp dụng | 1.5 |  |
| Một VOTE_ABORT -> GLOBAL_ABORT, rollback và nhả khóa | 1.5 |  |
| Participant không trả lời (timeout) -> ABORT | 1 |  |
| **Cộng** | **4** |  |

**Cách chấm tay:** `python3 main.py --demo`.
**Cần thấy:** Kịch bản 1 ra GLOBAL_ABORT, kịch bản 2 ra GLOBAL_COMMIT; có dòng chuyển trạng thái INIT → WAIT → COMMIT/ABORT.

### B. Stable Storage Write-Ahead Logging

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Coordinator ghi START_2PC / GLOBAL_* TRƯỚC khi gửi | 1 |  |
| Participant ghi VOTE_* trước khi trả lời | 0.75 |  |
| Ghi đồng bộ: fsync cho từng bản ghi | 0.75 |  |
| Dòng WAL bị cắt dở không làm mất bản ghi ghi sau reboot | 0.5 |  |
| **Cộng** | **3** |  |

**Cách chấm tay:** Đọc `wal.py`, `coordinator.execute`, `participant._vote`.
**Cần thấy:** `wal.append` (có `fsync`) đứng trước lệnh gửi tương ứng.

### C. Failure Injection & Log Recovery Test

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Participant crash ở READY -> reboot, replay WAL, hỏi Coordinator, commit | 1 |  |
| Coordinator crash ở WAIT -> reboot ghi GLOBAL_ABORT | 0.5 |  |
| Demo 4 process thật: VOTE_ABORT + crash/reboot đều đạt | 0.5 |  |
| **Cộng** | **2** |  |

**Cách chấm tay:** Xem kịch bản 3 trong trace và `logs/wal/p2.wal`; tạo lại bằng `python3 main.py --demo --keep-wal logs/wal`.
**Cần thấy:** P2 crash sau VOTE_COMMIT, reboot, replay WAL, hỏi DECISION, commit.

### D. Design Report & Documentation

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| DESIGN_REPORT.md: giới hạn blocking và cách phục hồi | 0.5 |  |
| Deliverable: file WAL (coordinator + 3 participant) và trace lỗi đã nộp | 0.5 |  |
| **Cộng** | **1** |  |

**Cách chấm tay:** Đọc `DESIGN_REPORT.md` mục 5, 6.
**Cần thấy:** Giải thích được vì sao participant READY bị kẹt, và cây quyết định phục hồi.

**TỔNG: ____ / 10**

## 4. Phần máy không chấm được
Với báo cáo và tài liệu, `verify.py` chỉ kiểm file có tồn tại, đủ độ dài và có các từ khóa. Nội dung đúng và rõ hay không phải do người đọc đánh giá. Các kiểm tra chức năng chỉ bao phủ những kịch bản liệt kê ở trên, không chứng minh mã đúng trong mọi trường hợp.
