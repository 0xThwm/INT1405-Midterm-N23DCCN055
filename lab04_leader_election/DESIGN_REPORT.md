# Lab 04 – Báo cáo thiết kế: Bầu cử leader bằng thuật toán Bully

## 1. Bài toán và mô hình hệ thống
Năm tiến trình P1..P5 chạy trên một máy, mỗi tiến trình là một process hệ điều hành riêng, giao tiếp qua TCP socket (cổng BASE_PORT + k). Ban đầu cả cụm coi P5 (id lớn nhất) là leader (coordinator). Kịch bản lỗi bắt buộc: P5 bị `terminate()`; các tiến trình còn sống phải tự phát hiện và chọn P4 mà không có người can thiệp.

Giả định: (a) mỗi tiến trình có id duy nhất và biết id của mọi tiến trình khác; (b) hệ đồng bộ, tức độ trễ có chặn trên nên timeout đáng tin; (c) lỗi kiểu crash-stop hoặc treo, không có lỗi Byzantine; (d) kênh truyền không sửa gói tin.

## 2. Kiến trúc
| Thành phần | Trách nhiệm |
|---|---|
| `transport.py` | RPC JSON một dòng trên TCP, server đa luồng, timeout ở phía gọi |
| `node.py` – `BullyNode` | Xử lý PING, STATUS, ELECTION, COORDINATOR; máy trạng thái bầu cử |
| `node.py` – `_monitor` | Failure detector: ping leader theo chu kỳ 0,5 giây |
| `node.py` – `_rejoin_check` | Tiến trình id cao hồi phục hoặc hết treo giành lại vai trò leader |
| `demo.py` | Khởi chạy 5 process, kill P5, hỏi STATUS để kiểm chứng |

Mỗi nút giữ hai biến trạng thái: `leader` và cờ `electing`, được bảo vệ bằng khóa. Luồng server và luồng giám sát chạy song song, nên khóa này ngăn một nút mở hai cuộc bầu cử cùng lúc.

## 3. Máy trạng thái thông điệp
1. **FOLLOWER**: ping leader. Không có phản hồi trong 0,4 giây hoặc kết nối bị từ chối thì chuyển sang ELECTING.
2. **ELECTING**: gửi `ELECTION` tới mọi id cao hơn. Nếu không ai trả `OK` thì thành LEADER. Nếu có `OK` thì chờ `COORDINATOR` tối đa 2 giây; hết hạn thì bầu lại (phòng trường hợp nút vừa trả OK bị chết).
3. **Nhận ELECTION**: trả `OK` rồi tự mở bầu cử. Nếu mình đã là leader thì gửi lại `COORDINATOR` cho người hỏi.
4. **LEADER**: gửi `COORDINATOR` tới mọi id thấp hơn.
5. **Nhận COORDINATOR**: chỉ chấp nhận từ id cao hơn mình, rồi quay về FOLLOWER.

Thời gian phát hiện lỗi xấp xỉ chu kỳ ping cộng timeout, tức dưới 1 giây với cấu hình mặc định. Chu kỳ ngắn hơn phát hiện nhanh hơn nhưng tốn thông điệp và dễ báo lỗi nhầm khi máy tải nặng.

Để trace demo luôn có đủ ba loại thông điệp, `demo.py` cố định P2 là tiến trình phát hiện đầu tiên (các nút khác ping rất thưa). Nếu để P4 phát hiện trước thì sẽ không có ai trả `OK`, vì nút cao hơn duy nhất là P5 đã chết. Khi chạy tay bằng `--node k`, mọi nút dùng cùng chu kỳ 0,5 giây.

## 4. Độ phức tạp thông điệp
Với N nút và leader vừa chết:

- **Trường hợp xấu nhất** (nút id thấp nhất phát hiện): số ELECTION = (N−1) + (N−2) + … + 1 = N(N−1)/2, bằng 10 khi N = 5. Số OK = (N−2)(N−1)/2 = 6 vì P5 không trả lời. Số COORDINATOR = N−2 = 3. Tổng là **O(N²)**.
- **Trường hợp tốt nhất** (nút cao thứ hai, P4, phát hiện): 1 ELECTION tới P5 và N−2 = 3 COORDINATOR, tức **O(N)**.
- **Trace demo** (P2 phát hiện): P2 gửi 3, P3 gửi 2, P4 gửi 1 thông điệp ELECTION; có 3 OK và 3 COORDINATOR.
- **Nhiều nút cùng phát hiện**: cờ `electing` chặn việc một nút mở trùng bầu cử, nhưng tổng số thông điệp vẫn bị chặn bởi bậc O(N²).
- **Chi phí nền**: mỗi chu kỳ có N−1 PING khi hệ ổn định, cộng N−1 STATUS do leader tự kiểm tra.

So sánh với Ring election: thông điệp đi theo vòng, một lần bầu cử tốn khoảng 2N thông điệp, tức **O(N)**, nhưng độ trễ tỉ lệ với N và phải sửa vòng khi một nút chết. Bully được chọn vì N nhỏ, độ trễ thấp và dễ kiểm chứng kịch bản P5 → P4.

## 5. Edge case
| Tình huống | Hành vi | Kiểm chứng |
|---|---|---|
| P5 chết | P4 thành leader | demo, `verify.py` |
| P5 và P4 cùng chết | P3 thành leader | `verify.py` |
| P1 khởi động bầu cử khi mọi nút sống | P5 vẫn thắng | `verify.py` |
| Leader khỏe | Không có bầu cử thừa | `verify.py` |
| Nút trả OK rồi chết trước khi công bố | Hết 2 giây thì bầu lại | đọc `start_election` |
| P5 **hồi phục** | Hỏi STATUS, thấy cụm theo id thấp hơn thì bầu cử và giành lại | `verify.py` |
| Leader **treo** | Timeout RPC phát hiện; khi chạy lại, nó thấy cụm theo người khác và khẳng định lại | đọc `_monitor` |

**Split-brain.** Khi mạng phân đôi, mỗi nửa có thể tự chọn một leader. Bully không đòi quorum nên không ngăn được điều này. Sau khi mạng nối lại, leader id cao nhất hỏi STATUS và gửi lại COORDINATOR, nên cụm hội tụ về một leader, nhưng các quyết định đã đưa ra trong lúc phân mạng không được hòa giải. Hướng khắc phục: chỉ cho phép làm leader khi nhận được đa số phiếu (3/5) và gắn số nhiệm kỳ (term/epoch) vào mọi thông điệp để loại leader cũ, như trong Raft.

## 6. Giới hạn
Danh sách thành viên là tĩnh. Thông điệp không được xác thực. Timeout cố định, chưa thích nghi theo độ trễ. Chưa mô phỏng phân mạng và chưa cài Ring.
