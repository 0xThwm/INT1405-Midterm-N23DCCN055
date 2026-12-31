# Lab 09 – Báo cáo bảo mật: Secure RPC với KDC

## 1. Thành phần
Ba vai trò chạy trên socket: KDC, Secure Server (Bob) và Client (Alice). KDC chia sẻ với mỗi principal một khóa dài hạn dẫn xuất bằng PBKDF2-HMAC-SHA256.

| Module | Trách nhiệm |
|---|---|
| `kdc.py` | Cấp khóa phiên K_AB và Ticket_Bob |
| `server.py` | Kiểm ticket, thử thách nonce, thực thi RPC, chống replay |
| `client.py` | Xin ticket, bắt tay, gọi RPC |
| `crypto.py`, `aes.py` | AES-CBC + HMAC-SHA256, dẫn xuất khóa |
| `wire.py`, `errors.py` | Đóng khung gói tin, kiểu lỗi |

## 2. Mô hình đe dọa
Kẻ tấn công nghe, chặn, sửa, chèn và phát lại mọi gói trên mạng, nhưng không biết khóa dài hạn và không phá được AES hay HMAC. KDC được tin cậy. Máy client và server không bị chiếm.

## 3. Giao thức (Needham-Schroeder khóa đối xứng)
1. A → KDC: A, B, R_A.
2. KDC → A: E_KA(R_A, B, K_AB, Ticket_Bob), với Ticket_Bob = E_KB(K_AB, A, exp).
3. A → B: Ticket_Bob.
4. B → A: E_KAB(R_B).
5. A → B: E_KAB(R_B − 1).
6. B → A: xác nhận sẵn sàng; sau đó là các RPC.

A kiểm R_A và tên đích trong bước 2 để loại phản hồi KDC cũ hoặc bị đổi đích. Bước 4 và 5 chứng minh phía gửi ticket thực sự nắm K_AB.

**Lỗi Denning-Sacco.** Bản gốc không cho B biết ticket cũ hay mới: nếu một K_AB cũ bị lộ, kẻ tấn công phát lại ticket cũ và trả lời được thử thách. Bản cài đặt thêm thời hạn `exp` (300 giây) vào ticket; B từ chối ticket hết hạn. Cửa sổ rủi ro được thu hẹp chứ không triệt tiêu.

## 4. Bảo mật kênh
Mỗi thông điệp là IV ngẫu nhiên 16 byte, bản mã AES-CBC và tag HMAC-SHA256, theo kiểu **encrypt-then-MAC**. Khóa mã hóa và khóa MAC được dẫn xuất riêng từ cùng một khóa gốc. Phần HMAC bao gồm nhãn ngữ cảnh (ticket, challenge, rpc-req, rpc-resp…), IV và bản mã, nên gói của bước này không dùng được cho bước khác. HMAC được so sánh hằng thời gian và kiểm **trước** khi giải mã, tránh padding oracle.

## 5. Chống replay
Mỗi RPC mang nonce 128 bit và timestamp, cả hai nằm trong phần được xác thực. Server từ chối timestamp lệch quá 30 giây và nonce đã thấy. Cache nonce dùng chung cho mọi kết nối có cùng K_AB, nên phát lại gói sang kết nối mới cũng bị phát hiện. Nonce quá hạn được dọn vì khi đó timestamp đã đủ để chặn. Phản hồi phải chứa đúng nonce của yêu cầu.

## 6. Kết quả kiểm thử tấn công
| Tấn công | Kết quả |
|---|---|
| Phát lại RPC cùng kết nối | REPLAY DETECTED |
| Phát lại sang kết nối mới | REPLAY DETECTED |
| Lật một bit trong gói | HMAC verification FAILED |
| Ticket giả | bị từ chối |
| Phát lại ticket, không biết K_AB | thử thách thất bại |

Trace: `logs/secure_rpc_trace.log`.

## 7. Giới hạn và hướng cải thiện
- Bí mật mẫu được hardcode trong `config.py`; salt PBKDF2 xác định theo tên. Triển khai thật cần kho bí mật và salt ngẫu nhiên.
- Cache nonce nằm trong RAM: server khởi động lại trong vòng 30 giây có thể nhận lại gói cũ.
- Phụ thuộc đồng hồ đồng bộ giữa hai phía.
- Không có forward secrecy: lộ khóa dài hạn thì giải mã được lưu lượng đã ghi. Có thể thêm Diffie-Hellman tạm thời.
- KDC là điểm lỗi đơn và không giới hạn tốc độ yêu cầu; yêu cầu gửi KDC không được xác thực.
- AES thuần Python dự phòng không chạy hằng thời gian, chỉ để học. Nên dùng AES-GCM hoặc TLS trong sản phẩm.
