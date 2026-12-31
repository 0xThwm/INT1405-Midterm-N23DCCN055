# Chương 04 – Distributed Leader Election Simulator

## Thông tin
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông cơ sở tại Thành phố Hồ Chí Minh
- **Học phần:** INT1405 – Hệ thống Phân tán
- **Mã sinh viên:** N23DCCN055
- **Họ và tên:** Huỳnh Thị Hồng Thắm
- **Email trường:** n23dccn055@student.ptithcm.edu.vn

## Mô tả bài tập
Bài tập thuộc **chương 04**.

- **Ngôn ngữ / công nghệ theo đề:** Python, Java, or Go (Multi-threaded Sockets) (bài này dùng Python)
- **Kiến trúc và nhiệm vụ:** 5 socket processes (P1..P5) implementing Bully or Ring election with coordinator crash injection (P5 terminated).
- **Sản phẩm phải nộp:** Executable simulator code, console election trace log, 2-page architectural design report.
- **Rubric:**
    - Election Protocol Logic (40%): Correct Bully Algorithm or Ring Election message state machine.
    - Automated Failure Detection (30%): Timeout detection upon coordinator P5 crash and automatic re-election of P4.
    - Execution Trace Output (20%): Clear console trace showing ELECTION, OK, and COORDINATOR messages.
    - Design Report (10%): 2-page architectural design report covering message complexity and edge cases.

## Cài đặt
- Python 3.10 trở lên
- Chỉ cần thư viện chuẩn, không cần `pip install`

```
git clone https://github.com/0xThwm/INT1405-Midterm-N23DCCN055.git
cd INT1405-Midterm-N23DCCN055/lab04_leader_election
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

Đề: 5 process P1..P5 giao tiếp qua socket, cài Bully **hoặc** Ring; fault injection: kill leader P5; deliverable: source, console trace, báo cáo thiết kế.
Tôi chọn **Bully Algorithm**.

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
python3 main.py --demo        # cổng 9502-9506
python3 main.py --test        # hoặc: python3 -m unittest discover
python3 main.py --node 3      # chạy tay P3 (mở 5 terminal cho 1..5)
```

| File | Vai trò |
|---|---|
| `node.py` | `BullyNode`: xử lý ELECTION / COORDINATOR / PING / STATUS, `start_election`, heartbeat `_monitor` |
| `transport.py` | Khung TCP JSON |
| `demo.py` | Khởi chạy 5 process, kill P5, kiểm chứng mọi node còn sống đồng ý leader mới |
| `test_leader_election.py` | 6 test (P5 chết → P4; P5 và P4 chết → P3; P1 khởi động bầu cử khi mọi node sống → P5; không bầu cử khi leader khỏe) |

### Thiết kế (báo cáo ngắn)
1. **Phát hiện lỗi**: mỗi node ping leader theo chu kỳ (0,5 s, lệch pha ngẫu nhiên). Không có phản hồi trong 0,4 s (hoặc kết nối bị từ chối) = timeout → khởi động bầu cử.
2. **Bầu cử**: gửi `ELECTION` tới mọi node có id cao hơn. Có ai trả lời `OK` thì chờ `COORDINATOR` (tối đa 2 s, hết hạn thì bầu lại). Không ai trả lời thì tự làm leader và gửi `COORDINATOR` tới mọi node thấp hơn.
3. **Người nhận ELECTION** trả `OK` rồi tự bầu cử; nếu mình đã là leader thì gửi lại `COORDINATOR` cho người hỏi (tránh bầu lại thừa).
4. **An toàn**: chỉ chấp nhận `COORDINATOR` từ id cao hơn mình; một node chỉ chạy một cuộc bầu cử tại một thời điểm.

Độ phức tạp thông điệp: khi P1 phát hiện đầu tiên, số `ELECTION` = 4 + 3 + 2 + 1 = N(N−1)/2 → O(N²) (nhìn thấy rõ trong trace).

### Kiến trúc và kịch bản lỗi
- **Kiến trúc**: mỗi Pk là một process riêng (`main.py --node k`) với một socket server TCP (cổng BASE_PORT+k, thread-per-connection) và một thread heartbeat/failure detector; thông điệp là JSON một dòng (`transport.py`).
- **Trace mẫu** khớp đề: `[SYSTEM] Active Leader P5 terminated.` → `[Pk] Timeout detected! Initiating Election...` → `Send ELECTION -> ...` → `Recv ELECTION -> Reply OK` → `Timeout waiting for P5 -> NEW LEADER!` → `Broadcast COORDINATOR victory to ...`.
- **Kịch bản lỗi**: (a) P5 chết (kết nối bị từ chối) → P4; (b) P5 và P4 chết → P3; (c) leader treo (không chết nhưng không trả lời) vẫn bị phát hiện nhờ timeout RPC; (d) leader khỏe → không có bầu cử thừa.
- **So sánh Ring**: Ring chỉ tốn O(N) thông điệp mỗi vòng nhưng cần cấu trúc vòng và chịu được node đứt; Bully nhanh khi id cao còn sống nhưng O(N²) trong trường hợp xấu. Bully giả định hệ đồng bộ (timeout đáng tin), nếu timeout sai có thể có hai leader tạm thời (split-brain) cho tới khi node id cao hơn khẳng định.

### Giới hạn
P5 hồi phục sẽ hỏi `STATUS` rồi giành lại leader (`_rejoin_check`). Chưa xử lý phân mạng (split-brain) và chưa cài Ring.

Trong `--demo`, P2 được cố định là tiến trình phát hiện lỗi đầu tiên để trace luôn có đủ ELECTION / OK / COORDINATOR.
