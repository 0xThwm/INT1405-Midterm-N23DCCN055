"""Các exception dùng chung."""

from __future__ import annotations


class AuthError(Exception):
    """HMAC sai / dữ liệu bị sửa / ticket không hợp lệ / replay."""


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class RPCError(Exception):
    pass
