# Lab 10 – Báo cáo thiết kế: Multicast nhóm an toàn với LKH và ABAC

## 1. Kiến trúc
Key Server quản lý cây khóa nhị phân cho tối đa 8 client, kết nối qua TCP.

| Module | Trách nhiệm |
|---|---|
| `lkh_tree.py` | Cây khóa: bootstrap, join, leave |
| `key_server.py` | Xác thực lệnh (HMAC + nonce), gọi ABAC, phát rekey và multicast |
| `key_holder.py`, `group_client.py` | Giữ khóa trên đường đi, giải mã |
| `abac.py` | Bộ đánh giá chính sách |
| `crypto.py`, `wire.py` | AES-256-GCM, đóng khung gói tin |

## 2. Logical Key Hierarchy
Lá ứng với khóa riêng của từng thành viên, gốc K_0 là khóa nhóm. Mỗi thành viên biết các khóa trên đường từ lá tới gốc, tức log2 N = 3 khóa nhóm ngoài khóa lá.

- **Join**: thay mọi khóa trên đường của thành viên mới. Thành viên cũ nhận tối đa h khối (khóa mới mã hóa bằng khóa cũ), người mới nhận h khối mã hóa bằng khóa lá của mình.
- **Leave**: thay các khóa trên đường của người rời, từ dưới lên. Mỗi khóa mới được mã hóa bằng khóa của từng con còn thành viên, không bao giờ cho nhánh chỉ có người rời. Cần tối đa 2h − 1 khối.

Cả hai đều là O(log N). Với N = 8, leave tốn 5 khối; slide ghi d·h = 6 là chặn trên. Với N = 1024 tốn 19 khối thay vì 1023 khi phân phối phẳng.

## 3. Forward secrecy và backward secrecy
Rubric midterm gắn "Join = Forward Secrecy" và "Leave = Backward Secrecy". Nhiều tài liệu chuẩn đặt tên **ngược lại** (backward secrecy: người mới không đọc được tin cũ; forward secrecy: người rời không đọc được tin sau). Để không nhầm, báo cáo này kiểm chứng theo **tính chất**, không theo tên:

- Người mới vào không giải mã được M0 đã gửi trước đó.
- Người đã rời không giải mã được M2 gửi sau đó, dù bắt được mọi gói rekey.

## 4. Mã hóa multicast
Payload được mã hóa bằng AES-256-GCM dưới khóa gốc đang hiệu lực. Dữ liệu xác thực đi kèm gồm epoch, phiên bản khóa gốc và id người gửi; sửa bất kỳ phần nào làm xác thực thất bại. Client chỉ nhận khóa có phiên bản mới hơn nên gói rekey cũ phát lại không hạ cấp được khóa.

## 5. ABAC
Chính sách mặc định: cho phép khi Subject có role `Publisher`, Action là `multicast` và Time trong 08:00–18:00 (tính cả hai biên). Mặc định từ chối, và rule DENY thắng ALLOW. Server đánh giá **trước** khi mã hóa và phát, nên yêu cầu bị từ chối không tạo ra gói nào trên mạng.

## 6. Checklist xác minh
| # | Kiểm tra | Cách tái hiện |
|---|---|---|
| 1 | Join phát tối đa h khối broadcast | `verify.py` |
| 2 | Người mới không đọc được M0 | `main.py --demo`, bước 2 |
| 3 | Leave phát tối đa 2h − 1 khối | demo bước 4, bảng scaling |
| 4 | Người rời không đọc được M2 | demo bước 5 |
| 5 | Thành viên còn lại đều đọc được M2 | demo bước 5 |
| 6 | 100 lượt join/leave ngẫu nhiên vẫn đồng bộ | `verify.py` |
| 7 | Sửa bản mã hoặc đổi người gửi bị từ chối | `verify.py` |
| 8 | Subscriber và ngoài giờ bị chặn | demo bước 6 |

Trace: `logs/secrecy_trace.log`.

## 7. Giới hạn
Dung lượng cây cố định. Gói rekey không được ký bằng khóa bất đối xứng, nên một thành viên trong nhóm giả danh Key Server được. GCM không chứng minh người gửi trong số những người có khóa nhóm. Thành viên rớt kết nối vẫn ở trong cây cho tới khi LEAVE, và chưa có cơ chế đồng bộ lại khóa cho người lỡ gói rekey. Secret đăng ký là chuỗi mẫu; một người rời rồi vào lại dùng cùng khóa lá.
