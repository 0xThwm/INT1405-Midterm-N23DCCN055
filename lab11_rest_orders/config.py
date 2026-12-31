"""Cấu hình Lab 11 (chỉ dùng cho lab: bí mật hardcode)."""

HOST = "127.0.0.1"
PORT = 9501
API_PREFIX = "/api/v1"
JWT_SECRET = b"lab11-demo-secret-change-me"
JWT_TTL_SECONDS = 3600
FIRST_ORDER_ID = 101                      # khớp trace mẫu: /api/v1/orders/102

# user -> (password, role). Role 'admin' mới được ship đơn hàng và xem đơn của người khác.
USERS = {
    "alice": ("alice123", "customer"),
    "bob": ("bob123", "customer"),
    "admin": ("admin123", "admin"),
}
