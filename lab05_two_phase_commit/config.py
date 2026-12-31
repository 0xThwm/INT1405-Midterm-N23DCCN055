"""Hằng số cấu hình Lab 05."""
from __future__ import annotations

HOST = "127.0.0.1"
COORD_PORT = 9600                 # Coordinator
PARTICIPANT_BASE = 9600           # Participant Pk nghe ở PARTICIPANT_BASE + k (k = 1..3)
N_PARTICIPANTS = 3
RPC_TIMEOUT_S = 1.0               # quá hạn khi chờ vote/ACK => coi là timeout (vote = ABORT)
RECOVERY_RETRY_S = 0.3            # participant in-doubt hỏi lại coordinator sau mỗi khoảng này


def participant_port(pid: int, base: int = PARTICIPANT_BASE) -> int:
    return base + pid
