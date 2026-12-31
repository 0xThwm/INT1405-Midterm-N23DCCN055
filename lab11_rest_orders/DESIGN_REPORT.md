# Lab 11 – Báo cáo thiết kế: REST Order Management

## 1. Kiến trúc
`server.py` là vỏ HTTP đa luồng; `app.py` chứa bảng route và logic REST không phụ thuộc I/O; `store.py` giữ máy trạng thái đơn hàng có khóa; `jwt_utils.py` ký và kiểm JWT; `openapi_spec.py` sinh `openapi.yaml` từ chính bảng route. Dịch vụ viết bằng thư viện chuẩn Python, không dùng Flask hay FastAPI.

## 2. Tài nguyên và verb
| Method | Đường dẫn (`/api/v1`) | Thành công | Ghi chú |
|---|---|---|---|
| POST | /auth/token | 200 | cấp JWT |
| GET | /orders, /orders/{id} | 200 | an toàn, idempotent |
| POST | /orders | 201 + Location | không idempotent |
| PUT | /orders/{id} | 200 | idempotent, thay toàn bộ items |
| DELETE | /orders/{id} | 204 | idempotent; lần hai trả 404 |
| POST | /orders/{id}/pay, ship, cancel | 200 | chuyển trạng thái |

Đây là mức Richardson 2 (tài nguyên, verb, status code) cộng hypermedia của mức 3.

## 3. Trạng thái và HATEOAS
`CREATED → PAID → SHIPPED`; `CANCELLED` đi từ CREATED hoặc PAID. Mỗi đơn trả `_links` chỉ gồm hành động hợp lệ ở trạng thái hiện tại, nên client đi theo link thay vì tự ghép URL.

| Trạng thái | Link ngoài self/collection |
|---|---|
| CREATED | update, delete, pay, cancel |
| PAID | ship, cancel |
| SHIPPED | không có |
| CANCELLED | delete |

## 4. JWT và xử lý lỗi
JWT HS256 với `sub`, `role`, `iat`, `exp`. Bộ lọc yêu cầu `Bearer`, chỉ nhận HS256 (chặn `alg=none`), so chữ ký hằng thời gian và kiểm hạn.

| Mã | Ý nghĩa |
|---|---|
| 400 | JSON hỏng, dữ liệu sai, NaN hoặc số quá lớn |
| 401 | thiếu, sai hoặc hết hạn token |
| 403 | đúng người dùng nhưng không đủ quyền |
| 404 / 405 | không tìm thấy / sai method (kèm Allow) |
| 409 | hành động xung đột với trạng thái hiện tại |

Phân biệt 401 (chưa xác thực) với 403 (đã xác thực, không được phép). Body lỗi có cấu trúc thống nhất `error`.

## 5. Hợp đồng OpenAPI
`python3 main.py --export-spec` sinh đặc tả OpenAPI 3.0.3. Vì sinh từ bảng route nên đặc tả không lệch với server về đường dẫn và method. Hướng dẫn chạy và ví dụ `curl` nằm trong `README.md`; trace HTTP ở `logs/http_trace.log`.

## 6. Đồng thời và kiểm tra đầu vào
Server xử lý mỗi request trên một luồng riêng, vì vậy việc kiểm trạng thái và đổi trạng thái của đơn phải nằm trong cùng một vùng khóa; nếu không, hai lệnh pay đến cùng lúc có thể cùng thành công. Với hai lệnh DELETE đồng thời, một lệnh nhận 204, lệnh đến sau nhận 404. Đầu vào được kiểm trước khi chạm tới kho dữ liệu: số lượng và đơn giá có chặn trên, giá phải là số hữu hạn, header Content-Length sai hoặc quá lớn bị trả 400. Nhờ đó tổng tiền không bao giờ thành NaN và phản hồi luôn là JSON hợp lệ.

## 7. Giới hạn
Dữ liệu chỉ nằm trong RAM. Tài khoản và bí mật JWT là giá trị mẫu trong `config.py`. Không có HTTPS, refresh token, phân trang, ETag hay Idempotency-Key cho POST, nên client gửi lại POST /orders sẽ tạo đơn trùng.
