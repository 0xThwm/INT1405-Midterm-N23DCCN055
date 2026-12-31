"""Hằng số cấu hình và bí mật mẫu (chỉ cho lab)."""

from __future__ import annotations


HOST = "127.0.0.1"


KDC_PORT = 9301


SERVER_PORT = 9302


REPLAY_WINDOW = 30.0          # giây


TICKET_LIFETIME = 300.0       # giây


SOCK_TIMEOUT = 10.0


# Bí mật dài hạn mẫu cho lab (thực tế phải cấp phát/lưu an toàn, KHÔNG hardcode).
DEFAULT_SECRETS = {"Alice": b"alice-secret", "Bob": b"bob-secret"}
