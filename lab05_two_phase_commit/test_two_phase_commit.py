"""Unit test cho Lab 05 (node chạy bằng thread trong cùng process)."""
from __future__ import annotations

import os
import tempfile
import time
import unittest

import transport
from coordinator import Coordinator
from participant import Participant
from wal import WriteAheadLog


def wait_for(pred, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return pred()


class Base(unittest.TestCase):
    port = 18600

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.base = type(self).port
        self.parts, self.coord = {}, None

    def tearDown(self):
        for p in self.parts.values():
            p.stop()
        if self.coord:
            self.coord.stop()

    def wal(self, name):
        return os.path.join(self.dir, name)

    def boot(self, crash_hooks=None):
        self.coord = Coordinator(self.wal("c.wal"), port=self.base, base=self.base, vote_timeout=0.5, quiet=True).start()
        for i in (1, 2, 3):
            hook = (crash_hooks or {}).get(i)
            self.parts[i] = Participant(i, self.wal(f"p{i}.wal"), self.base, self.base, quiet=True, crash_hook=hook).start()


class WalTests(Base):
    def test_wal_append_read_and_truncated_tail(self):
        w = WriteAheadLog(self.wal("x.wal"))
        w.append({"rec": "A", "tx": 1}); w.append({"rec": "B", "tx": 1})
        with open(self.wal("x.wal"), "a", encoding="utf-8") as f:
            f.write('{"rec": "C", "tx"')                     # dòng cuối bị cắt dở do crash
        self.assertEqual([r["rec"] for r in w.read_all()], ["A", "B"])


class ProtocolTests(Base):
    port = 18610

    def test_all_commit(self):
        self.boot()
        self.assertEqual(self.coord.execute(1, {1: ("k", 1), 2: ("k", 2), 3: ("k", 3)}), "COMMIT")
        self.assertEqual([self.parts[i].store for i in (1, 2, 3)], [{"k": 1}, {"k": 2}, {"k": 3}])
        self.assertTrue(all(not self.parts[i].locks for i in (1, 2, 3)))

    def test_one_abort_vote_aborts_everyone_and_rolls_back(self):
        self.boot()
        self.parts[3].locks["k"] = "ADMIN"                   # P3 xung đột khóa
        self.assertEqual(self.coord.execute(2, {1: ("k", 1), 2: ("k", 2), 3: ("k", 3)}), "ABORT")
        self.assertEqual([self.parts[i].store for i in (1, 2, 3)], [{}, {}, {}])
        self.assertEqual(self.parts[1].locks, {})            # khóa của P1, P2 đã được nhả
        self.assertEqual([r["rec"] for r in WriteAheadLog(self.wal("c.wal")).read_all()],
                         ["START_2PC", "GLOBAL_ABORT"])

    def test_vote_timeout_means_abort(self):
        self.boot()
        self.parts[2].stop()                                 # P2 không phản hồi
        self.assertEqual(self.coord.execute(3, {1: ("k", 1), 2: ("k", 2), 3: ("k", 3)}), "ABORT")
        self.assertEqual(self.parts[1].store, {})

    def test_wal_written_before_reply(self):
        self.boot()
        r = transport.rpc(self.base + 1, {"op": "VOTE_REQUEST", "tx": 9, "key": "k", "value": 1})
        self.assertEqual(r["vote"], "VOTE_COMMIT")
        self.assertEqual(WriteAheadLog(self.wal("p1.wal")).read_all()[0]["rec"], "VOTE_COMMIT")

    def test_duplicate_decision_is_idempotent(self):
        self.boot()
        self.coord.execute(4, {1: ("k", 1), 2: ("k", 2), 3: ("k", 3)})
        for _ in range(2):
            self.assertTrue(transport.rpc(self.base + 1, {"op": "GLOBAL_COMMIT", "tx": 4})["ack"])
        self.assertEqual(self.parts[1].store, {"k": 1})


class RecoveryTests(Base):
    port = 18620

    def test_participant_crash_in_ready_recovers_commit(self):
        crashed = {}
        def hook():                                          # mô phỏng crash ngay sau khi gửi phiếu: giữ nguyên WAL
            self.parts[2].down = True
            crashed["done"] = True
        self.boot({2: hook})
        self.parts[2].crash_after_vote = True
        self.assertEqual(self.coord.execute(7, {1: ("z", 1), 2: ("z", 2), 3: ("z", 3)}), "COMMIT")
        self.assertTrue(wait_for(lambda: crashed.get("done")))
        self.assertEqual(self.parts[2].store, {})            # chưa nhận quyết định
        self.assertEqual(self.parts[2].tx[7]["state"], "READY")
        self.parts[2].stop()
        reborn = Participant(2, self.wal("p2.wal"), self.base, self.base, quiet=True).start()   # reboot từ WAL
        self.parts[2] = reborn
        self.assertTrue(wait_for(lambda: reborn.store == {"z": 2}))
        self.assertEqual(reborn.locks, {})

    def test_participant_crash_in_init_has_no_log(self):
        p = Participant(1, self.wal("new.wal"), self.base, self.base, quiet=True)
        p.recover()
        self.assertEqual((p.store, p.tx), ({}, {}))          # không có log => ABORT cục bộ, không làm gì

    def test_coordinator_crash_in_wait_aborts_on_reboot(self):
        self.boot()
        WriteAheadLog(self.wal("c.wal")).append({"rec": "START_2PC", "tx": 8})   # chết sau START_2PC
        transport.rpc(self.base + 1, {"op": "VOTE_REQUEST", "tx": 8, "key": "k", "value": 1})  # P1 đã READY
        self.coord.stop()
        self.coord = Coordinator(self.wal("c.wal"), port=self.base, base=self.base, vote_timeout=0.5, quiet=True).start()
        self.assertTrue(wait_for(lambda: self.parts[1].tx[8]["state"] == "ABORT"))
        self.assertEqual(self.coord.decisions[8], "ABORT")

    def test_coordinator_crash_in_commit_retransmits(self):
        self.boot()
        transport.rpc(self.base + 1, {"op": "VOTE_REQUEST", "tx": 5, "key": "k", "value": 1})
        c = WriteAheadLog(self.wal("c.wal"))
        c.append({"rec": "START_2PC", "tx": 5}); c.append({"rec": "GLOBAL_COMMIT", "tx": 5})
        self.coord.stop()
        self.coord = Coordinator(self.wal("c.wal"), port=self.base, base=self.base, vote_timeout=0.5, quiet=True).start()
        self.assertTrue(wait_for(lambda: self.parts[1].store == {"k": 1}))

    def test_in_doubt_participant_waits_while_coordinator_undecided(self):
        self.boot()
        self.coord.running.add(6)                            # coordinator đang xử lý tx 6, chưa quyết định
        r = transport.rpc(self.base, {"op": "DECISION", "tx": 6})
        self.assertEqual(r["decision"], "UNKNOWN")
        self.assertEqual(transport.rpc(self.base, {"op": "DECISION", "tx": 99})["decision"], "ABORT")


class ReviewMath(unittest.TestCase):
    def test_review_problems_slide_51(self):
        self.assertEqual((2 + 1, 3 * 2 + 1), (3, 7))         # crash-stop N = k+1, Byzantine N = 3k+1
        self.assertAlmostEqual(990 / (990 + 10), 0.99)       # availability


class Tests:                                                 # gom nhóm cho main.py --test
    suites = (WalTests, ProtocolTests, RecoveryTests, ReviewMath)


if __name__ == "__main__":
    unittest.main()
