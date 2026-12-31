from __future__ import annotations

HOST = "127.0.0.1"
BASE_PORT = 9501          # tiến trình Pk nghe ở BASE_PORT + k
N_NODES = 5               # P1 .. P5
HEARTBEAT_S = 0.5         # chu kỳ kiểm tra leader
RPC_TIMEOUT_S = 0.4       # quá thời gian này coi như không phản hồi (timeout)
COORD_WAIT_S = 2.0        # chờ COORDINATOR sau khi nhận OK; hết hạn thì tự bầu lại
