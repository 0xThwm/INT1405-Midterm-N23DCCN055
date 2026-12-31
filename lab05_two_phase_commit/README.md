# Chương 05 – Two-Phase Commit (2PC) Simulator

## Thông tin
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông cơ sở tại Thành phố Hồ Chí Minh
- **Học phần:** INT1405 – Hệ thống Phân tán
- **Mã sinh viên:** N23DCCN055
- **Họ và tên:** Huỳnh Thị Hồng Thắm
- **Email trường:** n23dccn055@student.ptithcm.edu.vn

## Mô tả bài tập
Bài tập thuộc **chương 05**.

- **Ngôn ngữ / công nghệ theo đề:** Python, Java, or Go (Sockets + WAL) (bài này dùng Python)
- **Kiến trúc và nhiệm vụ:** 1 Coordinator + 3 Participant socket servers with synchronous Write-Ahead Logging (WAL) and abort/reboot recovery.
- **Sản phẩm phải nộp:** Coordinator & participant code, WAL log files, failure injection trace, design report.
- **Rubric:**
    - 2PC Protocol & State Machines (40%): Correct VOTE_REQUEST, GLOBAL_COMMIT, and GLOBAL_ABORT state transitions.
    - Stable Storage Write-Ahead Logging (30%): Synchronous append of state transitions to local WAL files before sending.
    - Failure Injection & Log Recovery Test (20%): Simulates participant VOTE_ABORT and crash/reboot WAL recovery.
    - Design Report & Documentation (10%): Well-structured documentation explaining blocking limits and recovery.

## Cài đặt
- Python 3.10 trở lên
- Chỉ cần thư viện chuẩn, không cần `pip install`

```
git clone https://github.com/0xThwm/INT1405-Midterm-N23DCCN055.git
cd INT1405-Midterm-N23DCCN055/lab05_two_phase_commit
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

Đề: 1 Coordinator + 3 Participant là socket server; Stable Storage = WAL ghi đồng bộ; failure injection: participant vote ABORT và reboot phục hồi từ log.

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

```
python3 main.py --demo        # 4 process, cổng 9600-9603
python3 main.py --test        # hoặc: python3 -m unittest discover  (~16 giây)
python3 main.py --role coordinator --wal-dir ./wal
python3 main.py --role participant --id 1 --wal-dir ./wal      # tương tự id 2, 3
```

| File | Vai trò |
|---|---|
| `wal.py` | `WriteAheadLog`: append + flush + `fsync`, đọc lại (bỏ dòng cuối bị cắt dở) |
| `participant.py` | Máy trạng thái INIT → READY → COMMIT/ABORT, bảng khóa, `recover()` từ WAL, hỏi Coordinator khi in-doubt |
| `coordinator.py` | `execute()` 2PC (START_2PC → VOTE_REQUEST → GLOBAL_*), timeout = ABORT, `DECISION`, `recover()` |
| `transport.py` | Khung TCP JSON (hỗ trợ callback "chạy ngay sau khi gửi response" để mô phỏng crash) |
| `demo.py` | 3 kịch bản: xung đột khóa, commit, crash + reboot |
| `test_two_phase_commit.py` | 12 test |

### Thiết kế
- **Quy tắc WAL**: mỗi chuyển trạng thái được ghi xuống đĩa **trước** khi gửi message (Coordinator ghi `START_2PC` trước `VOTE_REQUEST`, ghi `GLOBAL_*` trước khi multicast; Participant ghi `VOTE_*` trước khi trả lời).
- **Phase 1**: Participant kiểm tra khóa. Khóa đang bị giữ bởi giao dịch khác → `VOTE_ABORT`; không thì khóa và `VOTE_COMMIT`. Participant không phản hồi trong 1 s = coi là `VOTE_ABORT`.
- **Phase 2**: tất cả COMMIT → `GLOBAL_COMMIT` (Participant áp dụng giá trị, nhả khóa); ngược lại `GLOBAL_ABORT` (rollback, nhả khóa). Participant ghi quyết định vào log và trả ACK; xử lý lặp lại an toàn (idempotent).
- **Phục hồi (cây quyết định slide 32)**:
  - Participant chết ở INIT (log rỗng) → ABORT cục bộ.
  - Participant chết ở READY (có `VOTE_COMMIT`, chưa có quyết định) → giữ lại khóa, hỏi Coordinator (`DECISION`) cho tới khi biết kết quả. Đây là kịch bản 3 của demo.
  - Coordinator chết ở WAIT (có `START_2PC`, không có quyết định) → ghi `GLOBAL_ABORT` và multicast.
  - Coordinator chết ở COMMIT (có `GLOBAL_COMMIT`) → gửi lại quyết định.
- Giao dịch lạ (chưa từng có `START_2PC`) → Coordinator trả `ABORT` (presumed abort).

### Giới hạn
Coordinator chạy từng giao dịch một; một khóa/giá trị cho mỗi Participant mỗi giao dịch; 2PC vẫn **blocking** (coordinator chết khi participant đang READY thì participant phải chờ); không có 3PC.
