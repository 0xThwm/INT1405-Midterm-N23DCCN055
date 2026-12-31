from __future__ import annotations

import os
from typing import Callable, Dict, List, Optional, Tuple

from crypto import b64e, gcm_encrypt



# LKH key tree (logic thuần, không I/O)
class GroupFullError(Exception):
    pass


def _blk(epoch: int, node: int, ver: int, key: bytes,
         under: int, under_ver: int, under_key: bytes) -> dict:
    aad = f"blk|{epoch}|{node}|{ver}|{under}|{under_ver}".encode()
    return {"node": node, "ver": ver, "under": under, "under_ver": under_ver,
            "blob": b64e(gcm_encrypt(under_key, aad, key))}


class LKHTree:
    def __init__(self, capacity: int, leaf_key_fn: Callable[[int], bytes]):
        if capacity < 2 or capacity & (capacity - 1):
            raise ValueError("capacity phải là lũy thừa của 2 và >= 2")
        self.cap = capacity
        self.h = capacity.bit_length() - 1
        self.leaf_key_fn = leaf_key_fn
        self.cnt = [0] * (2 * capacity)                   # số thành viên dưới mỗi nút
        self.keys: Dict[int, Tuple[int, bytes]] = {}      # nút trong -> (ver, key)
        self.kver: Dict[int, int] = {}                    # bộ đếm ver đơn điệu theo nút
        self.leaf_of: Dict[int, int] = {}                 # member -> leaf node
        self.member_at: Dict[int, int] = {}               # leaf node -> member
        self.leaf_keys: Dict[int, bytes] = {}
        self.epoch = 0

    def path(self, leaf: int) -> List[int]:
        out, n = [], leaf >> 1
        while n >= 1:
            out.append(n)
            n >>= 1
        return out

    def _node_key(self, n: int) -> Tuple[int, bytes]:
        return (1, self.leaf_keys[n]) if n >= self.cap else self.keys[n]

    def _fresh(self, n: int) -> Tuple[int, bytes]:
        self.kver[n] = self.kver.get(n, 0) + 1
        return (self.kver[n], os.urandom(32))

    def root(self) -> Optional[Tuple[int, bytes]]:
        return self.keys.get(1)

    def _assign_leaf(self, member: int) -> int:
        pref = self.cap + member - 1
        if self.cap <= pref < 2 * self.cap and pref not in self.member_at:
            return pref
        for leaf in range(self.cap, 2 * self.cap):
            if leaf not in self.member_at:
                return leaf
        raise GroupFullError("nhóm đã đầy")

    def _attach(self, member: int, leaf: int) -> None:
        self.member_at[leaf], self.leaf_of[member] = member, leaf
        self.leaf_keys[leaf] = self.leaf_key_fn(member)

    def bootstrap(self, members: List[int]) -> None:
        for m in members:
            leaf = self._assign_leaf(m)
            self._attach(m, leaf)
            self.cnt[leaf] = 1
            for n in self.path(leaf):
                self.cnt[n] += 1
        for n in range(1, self.cap):
            if self.cnt[n] > 0:
                self.keys[n] = self._fresh(n)

    def path_blocks(self, member: int) -> List[dict]:
        leaf = self.leaf_of[member]
        return [_blk(self.epoch, n, *self.keys[n], leaf, 1, self.leaf_keys[leaf])
                for n in self.path(leaf)]

    def join(self, member: int) -> dict:
        if member in self.leaf_of:
            raise ValueError("đã là thành viên")
        leaf = self._assign_leaf(member)
        self._attach(member, leaf)
        self.epoch += 1
        e = self.epoch
        path = self.path(leaf)
        bcast, ucast = [], []
        for n in path:
            old = self.keys.get(n) if self.cnt[n] > 0 else None   # cnt chưa tính người mới
            new = self._fresh(n)
            self.keys[n] = new
            if old is not None:
                bcast.append(_blk(e, n, *new, n, old[0], old[1]))
            ucast.append(_blk(e, n, *new, leaf, 1, self.leaf_keys[leaf]))
        self.cnt[leaf] = 1
        for n in path:
            self.cnt[n] += 1
        return {"epoch": e, "leaf": leaf, "rekey_node": path[0],
                "broadcast": bcast, "unicast": ucast}

    # -- LEAVE -----------------------------------------------------------------
    def leave(self, member: int) -> dict:
        leaf = self.leaf_of.pop(member)
        del self.member_at[leaf]
        self.epoch += 1
        e = self.epoch
        path = self.path(leaf)
        self.cnt[leaf] = 0
        for n in path:
            self.cnt[n] -= 1
        blocks = []
        for n in path:                                    # bottom-up
            if self.cnt[n] == 0:
                self.keys.pop(n, None)                    # nhánh trống: bỏ khóa
                continue
            new = self._fresh(n)
            self.keys[n] = new
            for c in (2 * n, 2 * n + 1):
                if self.cnt[c] == 0:
                    continue                              # không mã hóa cho nhánh người rời
                ck = self._node_key(c)                    # nhánh người rời: khóa MỚI đã có
                blocks.append(_blk(e, n, *new, c, ck[0], ck[1]))
        del self.leaf_keys[leaf]
        return {"epoch": e, "rekey_node": path[0], "blocks": blocks}
