# Chương 10 – Secure Group Multicast & ABAC Policy Simulator

## Thông tin
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông cơ sở tại Thành phố Hồ Chí Minh
- **Học phần:** INT1405 – Hệ thống Phân tán
- **Mã sinh viên:** N23DCCN055
- **Họ và tên:** Huỳnh Thị Hồng Thắm
- **Email trường:** n23dccn055@student.ptithcm.edu.vn

## Mô tả bài tập
Bài tập thuộc **chương 10**.

- **Ngôn ngữ / công nghệ theo đề:** Python, Java, or Go (Sockets + AES-GCM) (bài này dùng Python)
- **Kiến trúc và nhiệm vụ:** Key Controller managing LKH binary tree across 8 multicast clients (O(log N) Join/Leave), AES-256-GCM, and ABAC engine.
- **Sản phẩm phải nộp:** Key Server & client code, forward/backward secrecy verification trace, design report.
- **Rubric:**
    - LKH Binary Tree & Rekeying Logic (35%): Implements O(log N) Join (Forward Secrecy) and Leave (Backward Secrecy) rekeying.
    - AES Multicast Encryption & Decryption (30%): Encrypts multicast payloads using AES-256-GCM with active root group key.
    - ABAC Policy Engine Evaluation (25%): Enforces Subject, Action, and Time attributes before dispatching messages.
    - Code Structure & Design Report (10%): Clean socket/tree implementation and verification checklist report.

## Cài đặt
- Python 3.10 trở lên
- Chỉ cần thư viện chuẩn, không cần `pip install`

```
git clone https://github.com/0xThwm/INT1405-Midterm-N23DCCN055.git
cd INT1405-Midterm-N23DCCN055/lab10_group_multicast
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

Yêu cầu: chỉ Python 3.10+. Nếu có `cryptography` thì dùng (nhanh hơn); nếu không, `crypto.py` tự dùng AES-256-GCM thuần Python (đã kiểm với vector NIST) nên không cần `pip install`.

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
python3 main.py --demo
python3 main.py --test
python3 main.py --role server [--capacity 8 --init 1,2,4,5,6,7,8]    # process riêng
python3 main.py --role client --id 3                                # stdin: "send <text>" | "leave"
```

| File | Vai trò |
|---|---|
| `config.py` | Host, cổng (9401) |
| `crypto.py` | AES-256-GCM, HMAC cho lệnh, base64 |
| `wire.py` | Framing JSON qua TCP, log |
| `lkh_tree.py` | Cây LKH nhị phân: bootstrap, join (h khối broadcast + unicast), leave (≤ 2h−1 khối) |
| `key_holder.py` | Phía thành viên: giữ khóa, áp dụng rekey, giải mã multicast |
| `abac.py` | ABAC: deny-by-default, DENY thắng ALLOW; rule Publisher + 08:00–18:00 (inclusive) |
| `key_server.py` | Key Server TCP: xác thực lệnh (HMAC + nonce), JOIN/LEAVE/SEND, phát rekey/multicast |
| `group_client.py` | Client: reader thread nhận REKEY/MCAST |
| `demo.py` | Kịch bản đầy đủ + bảng scaling |
| `roles.py` | Chạy server/client ở process riêng |
| `test_group_multicast.py` | 7 unit test (gồm test ngẫu nhiên 200 thao tác kiểm secrecy) |

**Lưu ý so với slide 39.** Rời nhóm tạo 2h−1 = 5 khối cho N=8 (slide ghi 6 = d·h, là chặn trên); mã hóa khóa mới cho cả nhánh
người rời sẽ làm hỏng bảo mật. Slide gọi rekey khi rời là "Backward Secrecy"; nhiều tài liệu gọi là forward secrecy.

**Giới hạn.** Capacity cố định (không tự mở rộng cây); secret đăng ký là chuỗi mẫu; demo chạy server/client cùng 1 process
(dùng `--role` để tách); thành viên rớt kết nối vẫn nằm trong cây tới khi LEAVE.
