# RUBRIC – Lecture 04 – Distributed Leader Election Simulator

- Ngôn ngữ đề yêu cầu: Python, Java, or Go (Multi-threaded Sockets). Bài này dùng Python.
- Sản phẩm phải nộp: Executable simulator code, console election trace log, 2-page architectural design report.
- Bằng chứng: `node.py`, `transport.py`, `demo.py` · `logs/election_trace.log` · `DESIGN_REPORT.md` / `.pdf`
- Thang điểm: tối đa **10** (trọng số %, mỗi 10% = 1 điểm).

## 1. Tiêu chí (nguyên văn đề midterm)

| Tiêu chí | Trọng số | Điểm tối đa |
|---|---|---|
| Election Protocol Logic (40%): Correct Bully Algorithm or Ring Election message state machine. | 40% | 4 |
| Automated Failure Detection (30%): Timeout detection upon coordinator P5 crash and automatic re-election of P4. | 30% | 3 |
| Execution Trace Output (20%): Clear console trace showing ELECTION, OK, and COORDINATOR messages. | 20% | 2 |
| Design Report (10%): 2-page architectural design report covering message complexity and edge cases. | 10% | 1 |

## 2. Chấm tự động

```
python3 verify.py      # Windows: py verify.py
```

Cần Python 3.10+, không cần cài thư viện. Kết quả in PASS/FAIL, `TỔNG ĐIỂM x/10` và ghi `verify_result.json`. Exit code 0 khi đạt 10/10, ngược lại 1. Lần chạy ghi thêm `logs/verify_*.log`.
`verify.py` độc lập với `grade.py` (bộ kiểm tra cũ, thang 100).

## 3. Phiếu chấm chi tiết (dùng được cho chấm tay)

Mỗi dòng đúng bằng một kiểm tra trong `verify.py`; đạt thì cho đủ điểm, không đạt thì 0.

### A. Election Protocol Logic

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Kill P5 -> P1..P4 cùng nhận P4 làm leader | 1.5 |  |
| Kill P5 và P4 -> P1..P3 cùng nhận P3 | 1 |  |
| P1 khởi động bầu cử khi mọi node sống -> P5 vẫn thắng | 0.75 |  |
| Edge case: P5 hồi phục giành lại leader, không còn hai leader | 0.75 |  |
| **Cộng** | **4** |  |

**Cách chấm tay:** `python3 main.py --demo` rồi đọc `node.py` (`handle`, `start_election`).
**Cần thấy:** P2 gửi ELECTION cho id cao hơn, nhận OK, P4 gửi COORDINATOR; không nút nào nhận leader id thấp hơn mình.

### B. Automated Failure Detection

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Heartbeat tự phát hiện P5 chết và bầu lại P4 trong < 5 s, không can thiệp | 2 |  |
| Leader khỏe -> không có bầu cử sai | 0.5 |  |
| Demo 5 process thật: log 'Timeout detected!' và kết thúc exit 0 | 0.5 |  |
| **Cộng** | **3** |  |

**Cách chấm tay:** Mở 5 terminal `python3 main.py --node k` (k=1..5), rồi Ctrl+C ở P5.
**Cần thấy:** Không thao tác gì thêm, trong vài giây có `Timeout detected!` và P4 thành leader. Khởi động lại P5: nó giành lại leader.

### C. Execution Trace Output

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Trace có thông điệp ELECTION | 0.5 |  |
| Trace có thông điệp OK được nhận | 0.5 |  |
| Trace có COORDINATOR: P4 phát cho P1, P2, P3 | 0.5 |  |
| Deliverable: logs/election_trace.log đã nộp, ghi đúng kịch bản | 0.5 |  |
| **Cộng** | **2** |  |

**Cách chấm tay:** Xem console hoặc `logs/election_trace.log`.
**Cần thấy:** Thấy đủ ELECTION, OK, COORDINATOR, ghi rõ nút gửi và nhận. Demo cố định P2 phát hiện trước (xem báo cáo mục 3).

### D. Design Report

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| DESIGN_REPORT.md + bản PDF 2 trang | 0.3 |  |
| Báo cáo phân tích độ phức tạp thông điệp | 0.35 |  |
| Báo cáo phân tích edge case (hồi phục, split-brain, leader treo) | 0.35 |  |
| **Cộng** | **1** |  |

**Cách chấm tay:** Mở `DESIGN_REPORT.pdf`.
**Cần thấy:** Đúng 2 trang; có kiến trúc, độ phức tạp O(N²)/O(N), edge case và giới hạn.

**TỔNG: ____ / 10**

## 4. Phần máy không chấm được
Với báo cáo và tài liệu, `verify.py` chỉ kiểm file có tồn tại, đủ độ dài và có các từ khóa. Nội dung đúng và rõ hay không phải do người đọc đánh giá. Các kiểm tra chức năng chỉ bao phủ những kịch bản liệt kê ở trên, không chứng minh mã đúng trong mọi trường hợp.
