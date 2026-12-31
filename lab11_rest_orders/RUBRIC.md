# RUBRIC – Lecture 11 – RESTful Order Management & OpenAPI Simulator

- Ngôn ngữ đề yêu cầu: Python (Flask/FastAPI), Java (Spring Boot), or Go (Gin). Bài này dùng Python.
- Sản phẩm phải nộp: REST service code, OpenAPI 3.0 YAML spec, HTTP execution trace log.
- Bằng chứng: `app.py`, `server.py`, `store.py`, `jwt_utils.py` · `openapi.yaml` · `logs/http_trace.log` · `README.md`, `DESIGN_REPORT.md`
- Thang điểm: tối đa **10** (trọng số %, mỗi 10% = 1 điểm).

> **Lưu ý về stack:** cột Language/Stack của đề ghi Flask/FastAPI (với Python). Bài này viết bằng thư viện chuẩn Python, không dùng hai framework đó. Người chấm quyết định có tính đây là sai yêu cầu hay không.

## 1. Tiêu chí (nguyên văn đề midterm)

| Tiêu chí | Trọng số | Điểm tối đa |
|---|---|---|
| RESTful Resource Design & HTTP Verb Semantics (35%): Maps GET, POST, PUT, DELETE on /api/v1/orders with proper 2xx/4xx status codes. | 35% | 3.5 |
| HATEOAS Hypermedia Links & State Transitions (25%): Embeds _links in responses for valid order transitions (Pay, Cancel, Ship). | 25% | 2.5 |
| JWT Authentication Filter & Error Handling (25%): Validates Bearer JWT tokens and enforces 401/409 conflict handling. | 25% | 2.5 |
| OpenAPI 3.0 Contract Specification & Documentation (15%): Exports valid OpenAPI 3.0 YAML contract and clear API documentation. | 15% | 1.5 |

## 2. Chấm tự động

```
python3 verify.py      # Windows: py verify.py
```

Cần Python 3.10+, không cần cài thư viện. Kết quả in PASS/FAIL, `TỔNG ĐIỂM x/10` và ghi `verify_result.json`. Exit code 0 khi đạt 10/10, ngược lại 1. Lần chạy ghi thêm `logs/verify_*.log`.
`verify.py` độc lập với `grade.py` (bộ kiểm tra cũ, thang 100).

## 3. Phiếu chấm chi tiết (dùng được cho chấm tay)

Mỗi dòng đúng bằng một kiểm tra trong `verify.py`; đạt thì cho đủ điểm, không đạt thì 0.

### A. RESTful Resource Design & HTTP Verb Semantics

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| GET/POST/PUT/DELETE trên /api/v1/orders: 200/201+Location/204, PUT/DELETE idempotent | 2 |  |
| Mã lỗi 400 (kể cả NaN/số khổng lồ) / 404 / 405+Allow | 1.5 |  |
| **Cộng** | **3.5** |  |

**Cách chấm tay:** `python3 main.py --serve`, gọi bằng `curl` (ví dụ trong README).
**Cần thấy:** POST 201 + Location, GET 200, PUT 200, DELETE 204; dữ liệu sai 400, không có đơn 404.

### B. HATEOAS Hypermedia Links & State Transitions

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| _links đúng tập hành động ở mỗi trạng thái | 1.5 |  |
| Chuyển trạng thái Pay/Ship/Cancel; sai trạng thái -> 409 | 1 |  |
| **Cộng** | **2.5** |  |

**Cách chấm tay:** GET một đơn, pay, GET lại.
**Cần thấy:** `_links` đổi theo trạng thái (CREATED: pay/cancel; PAID: ship/cancel).

### C. JWT Authentication Filter & Error Handling

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| Thiếu / hết hạn / giả chữ ký / alg=none / ký tự lạ -> 401 | 1.75 |  |
| Phân quyền: đơn người khác và ship bởi khách -> 403 | 0.75 |  |
| **Cộng** | **2.5** |  |

**Cách chấm tay:** Gọi không token / token sửa; DELETE đơn đã trả tiền.
**Cần thấy:** 401 và 409.

### D. OpenAPI 3.0 Contract Specification & Documentation

| Kiểm tra | Điểm tối đa | Điểm chấm |
|---|---|---|
| openapi.yaml khớp đúng bảng route đang chạy | 0.75 |  |
| openapi.yaml hợp lệ OpenAPI 3.0 | 0.25 |  |
| Tài liệu API (README + DESIGN_REPORT) | 0.25 |  |
| Deliverable: logs/http_trace.log (nộp sẵn và chạy lại được) | 0.25 |  |
| **Cộng** | **1.5** |  |

**Cách chấm tay:** `python3 main.py --export-spec`, dán `openapi.yaml` vào editor.swagger.io.
**Cần thấy:** Không lỗi; đường dẫn và method khớp server.

**TỔNG: ____ / 10**

## 4. Phần máy không chấm được
Với báo cáo và tài liệu, `verify.py` chỉ kiểm file có tồn tại, đủ độ dài và có các từ khóa. Nội dung đúng và rõ hay không phải do người đọc đánh giá. Các kiểm tra chức năng chỉ bao phủ những kịch bản liệt kê ở trên, không chứng minh mã đúng trong mọi trường hợp.
