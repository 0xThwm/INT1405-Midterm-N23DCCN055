"""Unit test cho Lab 04 (node chạy bằng thread trong cùng process, thời gian ngắn)."""
from __future__ import annotations

import time
import unittest

from node import BullyNode


def cluster(base: int, n: int = 5):
    return {p: BullyNode(p, n=n, base_port=base, heartbeat=0.1, rpc_timeout=0.2,
                         coord_wait=1.0, quiet=True).start() for p in range(1, n + 1)}


def wait_for(pred, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return pred()


class Tests(unittest.TestCase):
    def tearDown(self):
        for n in getattr(self, "nodes", {}).values():
            n.stop()

    def test_leader_crash_elects_next_highest(self):
        self.nodes = nodes = cluster(18100)
        nodes[5].stop()                                           # leader P5 chết
        self.assertTrue(wait_for(lambda: all(nodes[p].leader == 4 for p in (1, 2, 3, 4))))

    def test_two_highest_crash_elects_p3(self):
        self.nodes = nodes = cluster(18200)
        nodes[5].stop(); nodes[4].stop()
        self.assertTrue(wait_for(lambda: all(nodes[p].leader == 3 for p in (1, 2, 3))))

    def test_all_alive_lowest_initiates_highest_wins(self):
        self.nodes = nodes = cluster(18300)
        nodes[1].start_election()                                 # P1 khởi động bầu cử khi mọi nút còn sống
        self.assertTrue(wait_for(lambda: all(nodes[p].leader == 5 for p in nodes)))

    def test_no_election_while_leader_healthy(self):
        self.nodes = nodes = cluster(18400)
        time.sleep(0.6)                                           # nhiều chu kỳ heartbeat, leader khỏe
        self.assertTrue(all(nodes[p].leader == 5 and not nodes[p].electing for p in nodes))

    def test_ignores_coordinator_from_lower_id(self):
        n = BullyNode(3, base_port=18500, quiet=True)
        n.handle({"op": "COORDINATOR", "leader": 2})
        self.assertEqual(n.leader, 5)                             # id thấp hơn bị bỏ qua
        n.handle({"op": "COORDINATOR", "leader": 4})
        self.assertEqual(n.leader, 4)

    def test_review_problems_slide_34(self):
        # Ricart-Agrawala: cùng timestamp -> so (T, id): (12, 1) < (12, 2) nên id nhỏ vào trước
        self.assertLess((12, 1), (12, 2))
        # Vòng (ring) cần đúng 2N message theo slide 39 (N=5 -> 10)
        self.assertEqual(2 * 5, 10)


if __name__ == "__main__":
    unittest.main()
