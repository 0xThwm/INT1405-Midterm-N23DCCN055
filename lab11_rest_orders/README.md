# Chương 11 – RESTful Order Management & OpenAPI Simulator

## Thông tin
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông cơ sở tại Thành phố Hồ Chí Minh
- **Học phần:** INT1405 – Hệ thống Phân tán
- **Mã sinh viên:** N23DCCN055
- **Họ và tên:** Huỳnh Thị Hồng Thắm
- **Email trường:** n23dccn055@student.ptithcm.edu.vn

## Mô tả bài tập
Bài tập thuộc **chương 11**.

- **Ngôn ngữ / công nghệ theo đề:** Python (Flask/FastAPI), Java (Spring Boot), or Go (Gin) (bài này dùng Python)
- **Kiến trúc và nhiệm vụ:** Richardson Level 2+ REST service (/api/v1/orders) with HTTP status codes, HATEOAS _links, JWT auth, and OpenAPI 3.0 YAML.
- **Sản phẩm phải nộp:** REST service code, OpenAPI 3.0 YAML spec, HTTP execution trace log.
- **Rubric:**
    - RESTful Resource Design & HTTP Verb Semantics (35%): Maps GET, POST, PUT, DELETE on /api/v1/orders with proper 2xx/4xx status codes.
    - HATEOAS Hypermedia Links & State Transitions (25%): Embeds _links in responses for valid order transitions (Pay, Cancel, Ship).
    - JWT Authentication Filter & Error Handling (25%): Validates Bearer JWT tokens and enforces 401/409 conflict handling.
    - OpenAPI 3.0 Contract Specification & Documentation (15%): Exports valid OpenAPI 3.0 YAML contract and clear API documentation.

## Cài đặt
- Python 3.10 trở lên
- Chỉ cần thư viện chuẩn, không cần `pip install`

```
git clone https://github.com/0xThwm/INT1405-Midterm-N23DCCN055.git
cd INT1405-Midterm-N23DCCN055/lab11_rest_orders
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

Dịch vụ quản lý đơn hàng REST (Richardson Level 3) viết bằng **Python stdlib** (không cần Flask/FastAPI), có JWT Bearer,
HATEOAS `_links` và đặc tả **OpenAPI 3.0.3 YAML** sinh tự động từ bảng route.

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

### Chạy

```bash
python3 main.py --demo                 # server thật + client urllib, 8 kịch bản, in trace và [VERIFY]
python3 main.py --serve [--port 9501]  # chạy server (users: alice/alice123, bob/bob123, admin/admin123)
python3 main.py --export-spec          # ghi openapi.yaml
python3 main.py --test                 # 17 unit test
./run_grader.sh                        # bộ chấm tự động, in TOTAL SCORE: X/100
```

Ví dụ với `curl`:

```bash
TOKEN=$(curl -s -X POST localhost:9501/api/v1/auth/token -d '{"username":"alice","password":"alice123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -i -H "Authorization: Bearer $TOKEN" -X POST localhost:9501/api/v1/orders -d '{"items":[{"sku":"PEN","qty":3,"price":1.5}]}'
```

### Cấu trúc file

| File | Vai trò |
|---|---|
| `app.py` | Logic REST thuần (không I/O): bảng `ROUTES`, JWT filter, ánh xạ verb/status, HATEOAS, trace |
| `store.py` | Mô hình `Order`, máy trạng thái, kho in-memory có khóa |
| `jwt_utils.py` | JWT HS256 viết tay (ký, kiểm tra chữ ký, `exp`, chặn `alg=none`) |
| `server.py` | Vỏ HTTP (`ThreadingHTTPServer`) bọc `Api` |
| `openapi_spec.py` | Sinh + kiểm tra OpenAPI 3.0.3 từ `ROUTES`, bộ phát YAML riêng |
| `openapi.yaml` | Đặc tả đã xuất |
| `demo.py` / `main.py` | Kịch bản demo / điểm vào |
| `test_rest_orders.py` | Unit test |
| `grade.py`, `run_grader.sh` | Chấm điểm tự động theo rubric slide 39 |

### Thiết kế

**Tài nguyên & verb** (`/api/v1`): `POST /auth/token`; `GET|POST /orders`; `GET|PUT|DELETE /orders/{id}`;
`POST /orders/{id}/{pay|ship|cancel}`. Chuyển trạng thái là `POST` trên sub-resource (không idempotent, đổi trạng thái);
`PUT`/`DELETE` idempotent (PUT thay toàn bộ `items`; DELETE lần hai trả 404, trạng thái cuối như nhau).

**Máy trạng thái**: `CREATED → PAID → SHIPPED`; `CANCELLED` từ `CREATED`/`PAID`. Hành động sai trạng thái → **409 Conflict**
(vd. `Cannot delete paid order`). `PUT` chỉ khi `CREATED`; `DELETE` chỉ `CREATED`/`CANCELLED`.

| Status | Khi nào |
|---|---|
| 200 / 201 / 204 | thành công / tạo mới (kèm `Location`) / xóa |
| 400 | JSON hỏng hoặc dữ liệu sai (`error.details` liệt kê từng lỗi) |
| 401 | thiếu, sai, hết hạn JWT (kèm `WWW-Authenticate`) |
| 403 | không phải chủ đơn; khách muốn `ship` |
| 404 | không có route / không có đơn |
| 405 | sai method (kèm `Allow`) |
| 409 | sai trạng thái |

**HATEOAS**: mỗi đơn có `_links` chỉ gồm hành động *hợp lệ ở trạng thái hiện tại*: `CREATED` → update/delete/pay/cancel;
`PAID` → ship/cancel; `SHIPPED` → chỉ self/collection; `CANCELLED` → delete. Client (xem `demo.follow`) đi theo link thay vì
tự ghép URL nên server đổi cấu trúc URL không làm vỡ client.

**JWT** (RFC 7519, HS256): claims `sub`, `role`, `iat`, `exp`. Bộ lọc kiểm tra: header `Bearer`, thuật toán chỉ HS256 (chặn
`alg=none`), chữ ký so sánh hằng-thời-gian, `exp`. Phân quyền: khách chỉ thấy/sửa đơn của mình; `admin` thấy tất cả và là
người duy nhất được `ship`. Đồng hồ được tiêm (`Api(clock=...)`) nên kiểm thử hết hạn không cần `sleep`.

**OpenAPI**: `openapi_spec.build_spec()` đọc `ROUTES` nên không thể lệch với server; `validate()` kiểm `$ref`, path param,
`operationId` duy nhất, security scheme, mã trạng thái. Có ví dụ request/response và schema `Order`, `Error`, `Link`...

**Trace** (khớp slide 39):
```
[HTTP GET /api/v1/orders/102] -> 200 OK | Payload + HATEOAS _links returned.
[HTTP POST /api/v1/orders/102/pay] -> 200 OK | JWT Validated | State Updated to PAID.
[HTTP DELETE /api/v1/orders/102] -> 409 Conflict | Cannot delete paid order
```

### Giới hạn
Kho dữ liệu in-memory (mất khi tắt server); bí mật JWT và user nằm trong `config.py` (chỉ để học); không có refresh token,
phân trang hay ETag; `openapi.yaml` được kiểm cấu trúc bằng `validate()` chứ không phải validator đầy đủ của OpenAPI.
