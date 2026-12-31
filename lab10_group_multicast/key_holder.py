"""Phía thành viên: giữ khóa, áp dụng rekey, giải mã multicast."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from crypto import InvalidTag, b64d, b64e, gcm_decrypt, gcm_encrypt
from lkh_tree import LKHTree


# --------------------------------------------------------------------------- #
# Phía thành viên: giữ khóa & áp dụng rekey
# --------------------------------------------------------------------------- #
class KeyHolder:
    def __init__(self, leaf: int, leaf_key: bytes):
        self.leaf = leaf
        self.keys: Dict[int, Tuple[int, bytes]] = {leaf: (1, leaf_key)}
        self.epoch = 0

    def apply_blocks(self, epoch: int, blocks: List[dict]) -> int:
        """Giải mã mọi khối giải được (lặp tới khi hết tiến triển). Trả số khóa học được."""
        learned, pending, progress = 0, list(blocks), True
        while progress:
            progress, rest = False, []
            for b in pending:
                held = self.keys.get(b["under"])
                if not held or held[0] != b["under_ver"]:
                    rest.append(b)
                    continue
                aad = f"blk|{epoch}|{b['node']}|{b['ver']}|{b['under']}|{b['under_ver']}".encode()
                try:
                    key = gcm_decrypt(held[1], aad, b64d(b["blob"]))
                except (InvalidTag, ValueError):
                    continue                              # khối giả/hỏng: bỏ
                cur = self.keys.get(b["node"])
                if cur is None or b["ver"] > cur[0]:      # chỉ nhận phiên bản mới hơn
                    self.keys[b["node"]] = (b["ver"], key)
                    learned += 1
                progress = True
            pending = rest
        return learned

    def root(self) -> Optional[Tuple[int, bytes]]:
        return self.keys.get(1)

    def decrypt_mcast(self, msg: dict) -> Optional[bytes]:
        r = self.root()
        if not r or r[0] != msg["root_ver"]:
            return None
        aad = f"mcast|{msg['epoch']}|{msg['root_ver']}|{msg['sender']}".encode()
        try:
            return gcm_decrypt(r[1], aad, b64d(msg["blob"]))
        except (InvalidTag, ValueError):
            return None


def encrypt_mcast(tree: LKHTree, sender: int, text: str) -> dict:
    ver, key = tree.root()
    aad = f"mcast|{tree.epoch}|{ver}|{sender}".encode()
    return {"type": "MCAST", "epoch": tree.epoch, "root_ver": ver, "sender": sender,
            "blob": b64e(gcm_encrypt(key, aad, text.encode()))}
