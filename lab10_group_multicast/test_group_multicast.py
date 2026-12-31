
from __future__ import annotations

import datetime as dt
import hashlib
import os
import random
import socket
import unittest
from typing import List

from abac import ABACPolicy, Request, Rule, default_policy
from config import HOST
from crypto import b64e
from group_client import GroupClient
from key_holder import KeyHolder
from key_server import KeyServer, serve
from lkh_tree import LKHTree
from wire import recv_msg, send_msg


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #
def _leafkey(m: int) -> bytes:
    return hashlib.sha256(f"m{m}".encode()).digest()


class Tests(unittest.TestCase):
    def test_review_math_slides_33_34(self):
        # RSA p=5,q=11,e=3
        self.assertEqual((5 * 11, 4 * 10), (55, 40))
        self.assertEqual((27 * 3) % 40, 1)
        self.assertEqual(pow(9, 3, 55), 14)
        self.assertEqual(pow(14, 27, 55), 9)
        # DH p=23,g=5,a=4,b=3
        A, B = pow(5, 4, 23), pow(5, 3, 23)
        self.assertEqual((A, B), (4, 10))
        self.assertEqual((pow(B, 4, 23), pow(A, 3, 23)), (18, 18))
        # LKH N=1024
        self.assertEqual((1024).bit_length() - 1, 10)
        self.assertEqual(10 + 1, 11)
        self.assertEqual(2 * 10, 20)
        self.assertAlmostEqual(1 - 20 / 1023, 0.98, places=2)

    def test_lkh_counts_n1024(self):
        t = LKHTree(1024, _leafkey)
        t.bootstrap(list(range(1, 1025)))
        h = KeyHolder(t.leaf_of[5], _leafkey(5))
        h.apply_blocks(0, t.path_blocks(5))
        self.assertEqual(len(h.keys), 11)                 # leaf + 10 path keys = h + 1
        res = t.leave(1)
        self.assertEqual(len(res["blocks"]), 2 * 10 - 1)  # 19 <= d*h = 20
        res = t.join(1)
        self.assertEqual(len(res["broadcast"]), 10)

    def test_n8_trace_counts(self):
        t = LKHTree(8, _leafkey)
        t.bootstrap([1, 2, 4, 5, 6, 7, 8])
        self.assertEqual(len(t.join(3)["broadcast"]), 3)  # "3 Encrypted Blocks"
        self.assertEqual(len(t.leave(7)["blocks"]), 5)    # 2h-1 (slide: d*h = 6 là chặn trên)

    def test_random_secrecy_properties(self):
        rng = random.Random(1234)
        cap = 16
        t = LKHTree(cap, _leafkey)
        members = {}
        ghosts: List[KeyHolder] = []
        ever_keys: set = set()

        def snapshot():
            return {k for _, k in t.keys.values()}

        t.bootstrap(rng.sample(range(1, cap + 1), 6))
        for m in list(t.leaf_of):
            h = KeyHolder(t.leaf_of[m], _leafkey(m))
            h.apply_blocks(0, t.path_blocks(m))
            members[m] = h
        ever_keys |= snapshot()
        for _ in range(200):
            outside = [i for i in range(1, cap + 1) if i not in members]
            if members and (not outside or rng.random() < 0.5):
                m = rng.choice(list(members))
                res = t.leave(m)
                ghosts.append(members.pop(m))
                msgs = res["blocks"]
                for h in members.values():
                    h.apply_blocks(res["epoch"], msgs)
                for g in ghosts:
                    g.apply_blocks(res["epoch"], msgs)    # kẻ nghe lén thấy mọi rekey
            else:
                m = rng.choice(outside)
                before = set(ever_keys)
                res = t.join(m)
                for h in members.values():
                    h.apply_blocks(res["epoch"], res["broadcast"])
                for g in ghosts:
                    g.apply_blocks(res["epoch"], res["broadcast"])
                nh = KeyHolder(res["leaf"], _leafkey(m))
                nh.apply_blocks(res["epoch"], res["unicast"])
                members[m] = nh
                held = {k for n, (_, k) in nh.keys.items() if n != res["leaf"]}
                self.assertFalse(held & before, "thành viên mới nắm khóa cũ (vi phạm backward secrecy)")
            ever_keys |= snapshot()
            cur = t.keys.get(1)
            for mem in members.values():                  # thành viên hiện tại luôn có root mới nhất
                self.assertEqual(mem.keys.get(1), cur)
            for g in ghosts:                              # người đã rời không bao giờ có khóa hiện tại
                cur_keys = snapshot()
                held = {k for n, (_, k) in g.keys.items() if n < cap}
                self.assertFalse(held & cur_keys, "người rời vẫn giữ khóa hiện hành")
            # người rời nếu join lại thì phải thành thành viên thật sự (loại khỏi ghosts)
            ghosts = [g for g in ghosts if g.leaf not in t.member_at]

    def test_replayed_or_forged_blocks_ignored(self):
        t = LKHTree(4, _leafkey)
        t.bootstrap([1, 2, 3])
        h = KeyHolder(t.leaf_of[1], _leafkey(1))
        h.apply_blocks(0, t.path_blocks(1))
        res = t.join(4)
        h.apply_blocks(res["epoch"], res["broadcast"])
        root_after = h.keys[1]
        self.assertEqual(h.apply_blocks(res["epoch"], res["broadcast"]), 0)  # replay: không đổi
        self.assertEqual(h.keys[1], root_after)
        bad = [dict(b, blob=b64e(os.urandom(60))) for b in res["broadcast"]]
        self.assertEqual(h.apply_blocks(res["epoch"] + 1, bad), 0)           # khối giả bị bỏ

    def test_abac(self):
        p = default_policy()
        pub = {"role": "Publisher"}
        sub = {"role": "Subscriber"}
        T = dt.time
        self.assertTrue(p.evaluate(Request(pub, "multicast", T(8, 0)))[0])    # biên dưới
        self.assertTrue(p.evaluate(Request(pub, "multicast", T(18, 0)))[0])   # biên trên
        self.assertFalse(p.evaluate(Request(pub, "multicast", T(7, 59)))[0])
        self.assertFalse(p.evaluate(Request(pub, "multicast", T(18, 1)))[0])
        self.assertFalse(p.evaluate(Request(sub, "multicast", T(10, 0)))[0])
        self.assertFalse(p.evaluate(Request(pub, "delete", T(10, 0)))[0])
        deny = Rule("blacklist", "DENY", lambda q: q.subject.get("id") == 9)
        p2 = ABACPolicy(p.rules + [deny])
        self.assertFalse(p2.evaluate(Request({"role": "Publisher", "id": 9}, "multicast", T(10, 0)))[0])

    def test_end_to_end_sockets(self):
        port = 19401
        roles = {1: "Publisher", 2: "Subscriber", 3: "Subscriber", 4: "Subscriber"}
        srv = KeyServer(4, roles, verbose=False)
        srv.clock = lambda: dt.time(10, 0)
        srv.bootstrap([1, 2, 3])
        tcp = serve(srv, port)
        try:
            c = {i: GroupClient(i, port, verbose=False) for i in roles}
            for i in (1, 2, 3):
                self.assertTrue(c[i].join())
            self.assertTrue(c[1].send("hello")[0])
            self.assertTrue(c[2].wait_inbox(1))
            old = srv.wire[-1]
            self.assertTrue(c[4].join())                          # nhóm đầy sau đó
            self.assertIsNone(c[4].try_decrypt(old))              # backward secrecy
            c4b = GroupClient(4, port, verbose=False)
            self.assertFalse(c4b.join())                          # đã kết nối
            c[3].leave()
            for i in (1, 2, 4):
                self.assertTrue(c[i].wait_epoch(2))
            self.assertTrue(c[1].send("after-leave")[0])
            self.assertTrue(c[2].wait_inbox(2))
            self.assertIsNone(c[3].try_decrypt(srv.wire[-1]))     # forward secrecy
            self.assertFalse(c[2].send("x")[0])                   # Subscriber bị ABAC chặn
            # lệnh sai MAC bị từ chối
            s = socket.create_connection((HOST, port), timeout=3)
            send_msg(s, {"type": "JOIN", "id": 3, "nonce": "n", "mac": "00"})
            self.assertEqual(recv_msg(s)["type"], "ERROR")
            s.close()
        finally:
            tcp.shutdown()


if __name__ == "__main__":
    unittest.main()
