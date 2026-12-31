# Chương 08 – Distributed Gossip & Quorum KV Store Simulator

## Thông tin
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông cơ sở tại Thành phố Hồ Chí Minh
- **Học phần:** INT1405 – Hệ thống Phân tán
- **Mã sinh viên:** N23DCCN055
- **Họ và tên:** Huỳnh Thị Hồng Thắm
- **Email trường:** n23dccn055@student.ptithcm.edu.vn

## Mô tả bài tập
Bài tập thuộc **chương 08**.

- **Ngôn ngữ / công nghệ theo đề:** Python, Java, or Go (TCP/UDP Sockets) (bài này dùng Python)
- **Kiến trúc và nhiệm vụ:** 5 replica servers (S1..S5) combining Gifford Quorums (NR, NW), 2s Push-Pull Anti-Entropy gossip, and Tombstones.
- **Sản phẩm phải nộp:** Replica & proxy code, anti-entropy convergence & tombstone trace logs, design report.
- **Rubric:**
    - Gifford Quorum Voting Implementation (35%): Configurable NR/NW thresholds and highest-version read resolution.
    - Anti-Entropy Sync Logic (30%): Periodic 2-second Push-Pull gossip synchronization between random peers.
    - Tombstone Handling (25%): Death Certificates (is_tombstone) for reliable distributed key deletions.
    - Documentation (10%): Clear code comments and architectural summary of convergence behavior.

## Cài đặt
- Python 3.10 trở lên
- Chỉ cần thư viện chuẩn, không cần `pip install`

```
git clone https://github.com/0xThwm/INT1405-Midterm-N23DCCN055.git
cd INT1405-Midterm-N23DCCN055/lab08_gossip_quorum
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
python3 main.py --demo                 # 5 process TCP (cổng 7001-7005), mất ~15-20 giây
python3 main.py --test
python3 main.py --replica 1            # chạy tay 1 replica (mở 5 terminal cho S1..S5)
```
Tùy chọn: `--base-port`, `--gossip-interval` (mặc định 2.0 giây theo đề).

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
| `config.py` | Hằng số, `port_of()` |
| `store.py` | Luật Gifford `validate_quorum`, `newer`, `Store` (value / version / is_tombstone), merge push-pull |
| `transport.py` | `rpc()` (client) và handler/server TCP (replica) |
| `node.py` | `ReplicaNode`: xử lý VERSION/PUT/GET/GOSSIP/DUMP, gossip thread mỗi 2 giây |
| `client.py` | `QuorumClient`: write/read/delete theo quorum, bỏ qua node chết |
| `demo.py` | Demo + kiểm tra chịu lỗi (N−NW = 2) |
| `test_gossip_quorum.py` | 7 unit test (gồm 1 test TCP end-to-end) |

**Anti-entropy (Push-Pull).** Mỗi 2 giây, mỗi replica chọn ngẫu nhiên một peer và gửi `GOSSIP` kèm toàn bộ bảng
`key -> {value, version, is_tombstone}` của mình (push); peer gộp theo "version cao hơn thắng" rồi trả lại các bản ghi mới
hơn / mà phía kia còn thiếu (pull). Sau một vòng trao đổi cả hai bên giống nhau, nên các replica lỡ ghi quorum (stale) hội tụ
sau O(log N) vòng. Đây là cơ chế anti-entropy theo Demers et al. (1987), khớp slide Lecture 08.

**Thiết kế.** Ghi: hỏi version qua NW replica, version mới = max+1, ghi lại đúng các replica đó (NW > N/2 nên hai quorum ghi luôn giao nhau).
Đọc: hỏi NR replica, lấy version cao nhất (NR+NW > N nên giao với write quorum). Xóa = tombstone (version+1) lan truyền như dữ liệu thường,
nên không bị hồi sinh. Replica chỉ nhận PUT của client khi version lớn hơn hẳn, nên hai ghi đồng thời không đè nhau (bên bị từ chối thử lại). Hòa version khi gossip: tie-break xác định (tombstone thắng, rồi so giá trị).

**Giới hạn.** Tombstone chưa dọn theo TTL; mỗi request mở 1 kết nối TCP; không xác thực giữa các node.
