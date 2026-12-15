"""Bounded per-run accounting and detached compact acquisition records."""
from pathlib import Path
import tempfile
import unittest

import test_world
from arena.certified_observation import CertifiedWorld, CertificateError, FULL_QUERIES
from arena.common import digest
from arena.compact_world import CompactWorld


class CompactLedgerTests(unittest.TestCase):
    prepare = test_world.WorldTests.prepare

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.world = CompactWorld(Path(directory.name)/"test.sqlite", conditional_reuse=True)
        self.addCleanup(self.world.store.close)

    def capture(self, pending, queries=FULL_QUERIES):
        return self.world.evidence({"task_id": pending["task_id"], "queries": list(queries)})

    def test_scoped_counts_and_order_match_full_ledger_for_interleaved_runs(self):
        first, a = self.prepare()
        self.capture(a)
        self.capture(a)
        self.world.stop(first["id"])
        second, b = self.prepare()
        self.capture(b, ("authorization",))
        self.capture(a)  # Finalized tasks are ineligible for reuse, still recorded.
        self.capture(b)
        self.capture(b)
        records = self.world.acquisition_ledger()
        self.assertEqual(len(records), 6)
        for rid in (None, first["id"], second["id"], "unknown"):
            self.assertEqual(self.world.observation_stats(rid), CertifiedWorld.observation_stats(self.world, rid))
            for tid in (None, a["task_id"], b["task_id"], "unknown"):
                expected = [r for r in records if (rid is None or rid == r["run_id"])
                            and (tid is None or tid == r["task_id"])]
                self.assertEqual(expected, self.world.acquisition_ledger(rid, tid))
        self.assertEqual(2, len(self.world._ledger_by_run))
        self.assertEqual(6, sum(map(len, self.world._ledger_by_run.values())))
        self.assertEqual(3, len(self.world.export(first["id"])["certified_observation"]["acquisitions"]))

    def test_nested_frame_ledger_and_export_values_are_independent(self):
        run, pending = self.prepare()
        key = pending["candidate"]["parts"][0]["receipt_id"]
        with self.world.store.tx():
            read = self.world.store.get("read", key)
            read["content_hash"] = {"untrusted": ["a", "żółć"]}
            self.world.store.put("read", key, read)
        measured = self.capture(pending)
        self.capture(pending)
        before = self.world.acquisition_ledger()
        measured["frame"]["data"]["reads"][0]["content_hash"]["untrusted"].clear()
        measured["frame"]["binding"]["queries"].clear()
        measured["cost"].clear()
        self.assertEqual(before, self.world.acquisition_ledger())
        export = self.world.export(run["id"])
        receipts = [e["data"] for e in export["events"] if e["kind"] == "measurement.receipt"]
        self.assertEqual(digest(before[0]["measurement"]), receipts[0]["raw_sha256"])
        self.assertEqual(digest(before[0]["scope"]), receipts[0]["binding"]["scope"])
        for rows in (self.world.acquisition_ledger(), export["certified_observation"]["acquisitions"]):
            rows[0]["measurement"]["reads"][0]["content_hash"]["untrusted"].clear()
            rows[0]["scope"]["queries"].clear()
            rows[0]["certificate"].clear()
            rows[1]["cost"].clear()
            self.assertIsNone(rows[1]["measurement"])
            self.assertIsNone(rows[1]["scope"])
        self.assertEqual(before, self.world.acquisition_ledger())

    def test_capacity_does_not_truncate_older_history_or_create_empty_indexes(self):
        self.world.ledger_limit = 2
        run, task = self.prepare()
        self.capture(task)
        self.capture(task)
        snapshot = self.world.acquisition_ledger(run["id"])
        with self.assertRaises(CertificateError):
            self.capture(task)
        for i in range(20):
            self.assertEqual([], self.world.acquisition_ledger(str(i)))
            self.assertEqual(0, self.world.observation_stats(str(i))["acquisitions"])
        self.assertEqual(snapshot, self.world.acquisition_ledger(run["id"]))
        self.assertEqual(1, len(self.world._ledger_by_run))
        self.assertEqual(2, len(self.world._ledger_by_run[run["id"]]))
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])


if __name__ == "__main__":
    unittest.main()
