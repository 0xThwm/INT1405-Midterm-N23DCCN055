"""Unit test cho Lab 08."""

from __future__ import annotations

import threading
import time
import unittest

from client import QuorumClient
from demo import _wait
from node import ReplicaNode
from store import Store, validate_quorum


# --------------------------------------------------------------------------- #
# Tests (không cần mạng cho logic; 1 test tích hợp TCP trong-process)
# --------------------------------------------------------------------------- #
class Tests(unittest.TestCase):
    def test_gifford_rules_slide33(self):
        validate_quorum(7, 3, 5)                          # Bài 1: PASS cả 2 luật
        self.assertEqual(3 + 5, 8)
        self.assertEqual(7 - 5, 2)                        # write fault tolerance = N-NW
        self.assertEqual(7 - 3, 4)                        # read fault tolerance  = N-NR

    def test_invalid_configs(self):
        with self.assertRaises(ValueError):
            validate_quorum(5, 2, 3)                      # 2+3 = 5 không > 5
        with self.assertRaises(ValueError):
            validate_quorum(5, 4, 2)                      # 4+2>5 nhưng NW=2 <= 2.5
        with self.assertRaises(ValueError):
            validate_quorum(5, 0, 5)

    def test_tombstone_beats_older_value_and_no_resurrection(self):
        a, b = Store(), Store()
        a.put("k", {"value": "x", "version": 1, "is_tombstone": False})
        b.put("k", {"value": "x", "version": 1, "is_tombstone": False})
        a.put("k", {"value": None, "version": 2, "is_tombstone": True})   # a xóa
        reply, _ = b.merge_push_pull(a.snapshot())                        # b gặp a
        self.assertTrue(b.get("k")["is_tombstone"])
        # a gặp lại b (b có bản cũ v1) -> a KHÔNG bị hồi sinh
        a.merge_push_pull({"k": {"value": "x", "version": 1, "is_tombstone": False}})
        self.assertTrue(a.get("k")["is_tombstone"])

    def test_push_pull_is_bidirectional(self):
        a, b = Store(), Store()
        a.put("only_a", {"value": 1, "version": 1, "is_tombstone": False})
        b.put("only_b", {"value": 2, "version": 1, "is_tombstone": False})
        reply, updated = b.merge_push_pull(a.snapshot())
        self.assertEqual(updated, ["only_a"])                              # push: b nhận
        self.assertIn("only_b", reply)                                     # pull: a sẽ nhận
        self.assertNotIn("only_a", reply)

    def test_equal_version_tiebreak_is_deterministic(self):
        e1 = {"value": "A", "version": 3, "is_tombstone": False}
        e2 = {"value": "B", "version": 3, "is_tombstone": False}
        s1, s2 = Store(), Store()
        s1.put("k", e1); s1.put("k", e2)
        s2.put("k", e2); s2.put("k", e1)
        self.assertEqual(s1.get("k"), s2.get("k"))

    def test_gossip_rounds_math_slide34(self):
        import math
        self.assertEqual(int(math.log2(1024)), 10)

    def test_end_to_end_tcp(self):
        """3 node thật trong cùng process (thread) + client: write/read/delete."""
        base = 17000
        nodes = [ReplicaNode(i, n=3, base_port=base, gossip_interval=0.2, quiet=True)
                 for i in (1, 2, 3)]
        for nd in nodes:
            threading.Thread(target=nd.serve_forever, daemon=True).start()
        time.sleep(0.3)
        c = QuorumClient(n=3, base_port=base, verbose=False)
        self.assertEqual(c.write("k", "v", nw=2, nr=2, prefer=[1, 2]), 1)
        self.assertEqual(c.read("k", nr=2, nw=2, prefer=[2, 3]), "v")      # giao tại S2
        self.assertEqual(c.write("k", "v2", nw=2, nr=2, prefer=[2, 3]), 2)  # version tăng
        c.delete("k", nw=2, nr=2)
        self.assertIsNone(c.read("k", nr=2, nw=2))
        self.assertTrue(_wait(lambda: all(
            (c.dump(i) or {}).get("k", {}).get("is_tombstone") for i in (1, 2, 3)), 10))
        for nd in nodes:
            nd._stop.set()


if __name__ == "__main__":
    unittest.main()
