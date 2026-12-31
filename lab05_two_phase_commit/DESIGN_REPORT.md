# Lab 05 – Báo cáo thiết kế: Two-Phase Commit với Write-Ahead Log

## 1. Mục tiêu và kiến trúc
Một Coordinator và ba Participant, mỗi bên là một socket server TCP. Mục tiêu là tính nguyên tử: mọi participant cùng commit hoặc cùng abort, kể cả khi có nút crash rồi khởi động lại. Mỗi nút có một file WAL riêng, đóng vai trò stable storage.

| Module | Trách nhiệm |
|---|---|
| `coordinator.py` | Pha 1 (bỏ phiếu), pha 2 (quyết định), trả lời `DECISION`, phục hồi |
| `participant.py` | Máy trạng thái, bảng khóa, kho dữ liệu, phục hồi |
| `wal.py` | Ghi nối đuôi, `flush` + `fsync`, đọc lại, cắt dòng ghi dở |
| `transport.py` | RPC JSON; cho phép chạy hàm ngay sau khi gửi phản hồi để bơm crash |

## 2. Máy trạng thái
- Coordinator: `INIT → WAIT → COMMIT | ABORT`. Vào WAIT sau khi ghi `START_2PC` và trước khi gửi `VOTE_REQUEST`.
- Participant: `INIT → READY → COMMIT | ABORT`, hoặc `INIT → ABORT` khi bỏ phiếu chống.

Coordinator chỉ gửi `GLOBAL_COMMIT` khi **mọi** phiếu là `VOTE_COMMIT`. Một `VOTE_ABORT`, một phản hồi lỗi hoặc timeout 1 giây đều dẫn tới `GLOBAL_ABORT`. Participant xử lý lặp lại an toàn: `VOTE_REQUEST` trùng trả lại phiếu cũ, quyết định trùng chỉ trả ACK.

## 3. Quy tắc WAL
Bản ghi luôn xuống đĩa **trước** khi thông điệp tương ứng rời khỏi nút:

| Nút | Ghi WAL | Sau đó mới gửi |
|---|---|---|
| Coordinator | `START_2PC` | `VOTE_REQUEST` |
| Coordinator | `GLOBAL_COMMIT` / `GLOBAL_ABORT` | quyết định |
| Participant | `VOTE_COMMIT` / `VOTE_ABORT` | phiếu |
| Participant | `GLOBAL_*` | ACK |

Mỗi bản ghi là một dòng JSON, được `fsync`. Nếu nút mất điện giữa lúc ghi, dòng cuối có thể dở dang. Khi mở lại log, phần dở bị cắt bỏ để bản ghi mới không dính vào nó; nếu không cắt, mọi bản ghi sau reboot sẽ không đọc được. Bỏ dòng dở là an toàn vì thông điệp tương ứng chưa được gửi.

## 4. Kịch bản bơm lỗi
1. **VOTE_ABORT**: khóa của P3 bị chiếm trước, P3 bỏ phiếu chống, cả ba rollback và nhả khóa.
2. **Đường commit**: cả ba đồng ý, dữ liệu được áp dụng.
3. **Crash ở READY rồi reboot**: P2 chết ngay sau khi gửi `VOTE_COMMIT`. P2 khởi động lại, replay WAL, thấy giao dịch đang in-doubt, giữ khóa, hỏi Coordinator và commit.

Trace nằm ở `logs/failure_injection_trace.log`, bốn file WAL ở `logs/wal/`.

## 5. Cách phục hồi
| Nút chết ở đâu | Dấu hiệu trong log | Hành động |
|---|---|---|
| Participant ở INIT | không có bản ghi của giao dịch | coi như abort cục bộ |
| Participant ở READY | có `VOTE_COMMIT`, chưa có quyết định | giữ khóa, hỏi `DECISION` lặp lại |
| Participant sau quyết định | có `GLOBAL_*` | redo nếu commit, bỏ qua nếu abort |
| Coordinator ở WAIT | có `START_2PC`, chưa có quyết định | ghi `GLOBAL_ABORT` và gửi |
| Coordinator sau quyết định | có `GLOBAL_*` | gửi lại quyết định |

Coordinator nạp log xong mới mở cổng, nên không bao giờ trả lời `DECISION` khi chưa biết lịch sử. Giao dịch hoàn toàn không có trong log được trả `ABORT` (presumed abort): vì `START_2PC` được ghi trước `VOTE_REQUEST`, giao dịch chưa có trong log thì chưa thể được commit.

## 6. Giới hạn blocking
2PC là giao thức **blocking**. Khi participant đã ở READY mà Coordinator chết, nó không được tự commit (có thể người khác đã bỏ phiếu chống) và cũng không được tự abort (Coordinator có thể đã ghi `GLOBAL_COMMIT`). Nó phải giữ khóa và chờ, làm các giao dịch khác trên cùng khóa bị từ chối.

Hướng giảm thiểu:
- Hỏi các participant khác (cooperative termination): giải quyết được nếu có nút đã nhận quyết định hoặc còn ở INIT, nhưng vẫn kẹt khi mọi nút sống đều READY. Lab này chưa cài.
- **3PC** thêm pha PRE-COMMIT để tránh kẹt khi chỉ có crash, đổi lại thêm một vòng thông điệp và không an toàn khi mạng phân đôi.
- Nhân bản Coordinator bằng đồng thuận (Paxos/Raft) để quyết định không phụ thuộc một máy.

## 7. Giới hạn khác
Coordinator chạy tuần tự từng giao dịch. Mỗi giao dịch ghi một khóa trên mỗi participant. WAL chưa có checkpoint hay nén. Thông điệp không được xác thực.
