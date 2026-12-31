# Lab 08 – Báo cáo thiết kế: Quorum KV Store với Gossip và Tombstone

## 1. Kiến trúc
Năm replica S1..S5 là năm socket server, cộng một proxy phía client (`QuorumClient`). Mỗi replica giữ bảng `key → {value, version, is_tombstone}` trong bộ nhớ.

| Module | Trách nhiệm |
|---|---|
| `store.py` | Luật Gifford, so sánh phiên bản, ghi từ client, gộp push-pull |
| `node.py` | Xử lý `VERSION`, `PUT`, `GET`, `GOSSIP`, `DUMP`; luồng gossip |
| `client.py` | Ghi, đọc, xóa theo quorum; bỏ qua replica chết |
| `transport.py` | RPC JSON trên TCP |

## 2. Gifford quorum
NR và NW cấu hình được, phải thỏa NR + NW > N (quorum đọc giao quorum ghi) và NW > N/2 (hai quorum ghi giao nhau). Cấu hình vi phạm bị từ chối trước khi gửi bất kỳ thông điệp nào.

| Cấu hình (N=5) | Đặc điểm |
|---|---|
| NR=1, NW=5 | đọc rẻ, ghi không chịu được nút chết |
| NR=3, NW=3 | cân bằng, ghi chịu được 2 nút chết |
| NR=2, NW=4 | đọc rẻ hơn, ghi chịu được 1 nút chết |

**Ghi**: hỏi version ở NW replica, lấy max + 1, rồi ghi vào đúng các replica đó. **Đọc**: hỏi NR replica và trả bản có version cao nhất; nếu bản đó là tombstone thì trả "không tìm thấy".

## 3. Ghi đồng thời
Hai client có thể cùng đọc version cũ và cùng chọn một số mới. Nếu replica cho phép bản "lớn hơn theo tie-break" ghi đè bản cùng version, cả hai client đều nhận đủ ACK và một lần ghi biến mất. Vì vậy `PUT` từ client chỉ được chấp nhận khi version **lớn hơn hẳn** version đang giữ (hoặc trùng y hệt do gossip đã mang tới). Do hai quorum ghi giao nhau, ít nhất một replica thấy xung đột; client bị từ chối chờ ngẫu nhiên rồi thử lại với version cao hơn. Tie-break xác định (tombstone thắng, rồi so giá trị) chỉ dùng khi gossip, để các replica chọn cùng một bản.

## 4. Anti-entropy Push-Pull
Mỗi 2 giây, mỗi replica chọn ngẫu nhiên một peer, gửi toàn bộ bảng của mình (push). Peer gộp các bản mới hơn và trả về những bản nó mới hơn hoặc bên gửi còn thiếu (pull). Peer chết thì bỏ qua và thử peer khác ở vòng sau.

## 5. Hành vi hội tụ
Phép gộp "lấy bản lớn nhất theo thứ tự (version, tombstone, value)" có tính giao hoán, kết hợp và lũy đẳng, nên thứ tự và số lần trao đổi không đổi kết quả. Khi không còn ghi mới, mọi replica sống hội tụ về cùng trạng thái (eventual consistency). Với gossip ngẫu nhiên, số vòng kỳ vọng để một cập nhật tới mọi nút tăng theo **O(log N)**; với N = 5 và chu kỳ 2 giây thường chỉ vài giây. Đây là tính chất xác suất, không phải chặn cứng. Replica vừa sống lại nhận đủ dữ liệu qua gossip.

## 6. Tombstone
Xóa không gỡ khóa khỏi bảng mà ghi một death certificate `is_tombstone = true` với version mới, cũng qua quorum ghi. Tombstone lan như dữ liệu thường và thắng mọi bản cũ, nên replica lỡ lệnh xóa không thể làm dữ liệu sống lại. Ghi lại khóa sau đó nhận version cao hơn tombstone nên hoạt động bình thường.

Trace hội tụ và tombstone: `logs/convergence_tombstone_trace.log`.

## 7. Giới hạn
- Một lần ghi thất bại (không đủ NW) có thể đã nằm ở vài replica và sau đó được gossip lan ra: báo lỗi không có nghĩa là đã rollback.
- Đọc không có read-repair.
- Tombstone chưa được dọn; nếu dọn, phải giữ lâu hơn thời gian lan truyền và thời gian một replica có thể vắng mặt.
- Dữ liệu chỉ nằm trong RAM; replica khởi động lại dựa vào gossip.
- Mỗi vòng gửi toàn bộ bảng; hệ lớn nên dùng digest hoặc Merkle tree.
