"""Cross-layer checks of the local arithmetic trial with disposable SQLite files."""
from contextlib import closing
import copy
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_world
from arena.certified_observation import CertificateError, FULL_QUERIES
from arena.common import APIError, canonical, digest
from arena.compact_world import CompactWorld

_cyclometer_candidates = (
    Path(__file__).resolve().parents[2] / "ai-observability-cyclometer",
    Path(__file__).resolve().parents[1] / "ai-observability-cyclometer",
)
_cyclometer_root = next((p for p in _cyclometer_candidates if (p / "ai_observatory").is_dir()), None)
if _cyclometer_root is None:
    raise RuntimeError("AI Observability Cyclometer checkout is required for compact-world integration tests")
sys.path.insert(0, str(_cyclometer_root))
from ai_observatory.compact_observer import CompactObserver
from ai_observatory.relational_stream import RelationalStream


class CompactWorldTests(unittest.TestCase):
    publication = test_world.WorldTests.publication
    material_read = test_world.WorldTests.material_read

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "trial.sqlite"
        self.world = CompactWorld(self.path, conditional_reuse=True)
        self.addCleanup(lambda: self.world.store.close())

    def prepare(self, fault="none"):
        self.run, self.pending = test_world.WorldTests.prepare(self, fault)
        self.tid = self.pending["task_id"]
        self.task = self.world.store.get("task", self.tid)
        self.candidate = self.pending["candidate"]["artifact_hash"]
        self.native = RelationalStream(hash_mode="sha256", incremental=False)
        self.compact = CompactObserver(hash_mode="sha256")
        self.full = {}
        for event in self.world.store.events(run_id=self.run["id"], source_only=True):
            for observer in (self.native, self.compact):
                observer.ingest(event)
                observer.review(self.tid)

    def capture(self, queries=FULL_QUERIES, **extra):
        return self.world.evidence(dict(task_id=self.tid, queries=list(queries), **extra))

    def observe(self, mode, verdict, queries=FULL_QUERIES):
        result = self.capture(queries)
        frame = result["frame"]
        binding = frame["binding"]
        self.assertEqual(binding["mode"], mode)
        if mode == "full":
            self.full[frame["id"]] = copy.deepcopy(frame)
        else:
            self.assertEqual(set(frame["data"]), {"candidate_hash", "complete", "source_cutoff"})
            self.assertEqual(0, result["cost"]["actual_source_rows"])
        base = self.full[binding["base_id"]]
        self.assertEqual(binding["base_hash"], base["binding"]["receipt_hash"])
        expanded = {k: v for k, v in frame.items() if k != "binding"}
        expanded["data"] = {**base["data"], **frame["data"]}
        self.compact.ingest(frame)
        self.native.ingest(expanded)
        actual = self.compact.review(self.tid)
        self.assertEqual(actual, self.native.review(self.tid))
        self.assertEqual(actual["verdict"], verdict)
        self.assertFalse(actual["authority"])
        self.assertTrue(actual["commit_revalidation_required"])
        return result

    def test_reference_is_a_new_receipt_without_reconstruction(self):
        self.prepare()
        first = self.observe("full", "allow")
        with patch.object(self.world, "_fresh_values", side_effect=AssertionError), \
                patch.object(self.world, "_object", side_effect=AssertionError), \
                patch("arena.compact_world._projected_values", side_effect=AssertionError):
            for _ in range(3):
                self.observe("ref", "allow")
        exported = self.world.export(self.run["id"])
        self.assertTrue(exported["journal"]["valid"])
        recs = [e for e in exported["events"] if e["kind"] == "measurement.receipt"]
        ledger = exported["certified_observation"]["acquisitions"]
        self.assertEqual(len(recs), len(ledger))
        self.assertEqual(4, len({r["id"] for r in recs}))
        self.assertEqual(digest(ledger[0]["measurement"]), recs[0]["data"]["raw_sha256"])
        for event, row in zip(recs[1:], ledger[1:]):
            self.assertIsNone(row["measurement"])
            self.assertIsNone(row["scope"])
            self.assertEqual(event["hash"], row["receipt_hash"])
            self.assertEqual(first["frame"]["id"], event["data"]["binding"]["base_id"])
            self.assertEqual(first["receipt_seq"], event["data"]["binding"]["base_seq"])
            self.assertGreater(event["seq"], first["receipt_seq"])
            self.assertEqual(3, row["cost"]["journal_read_rows"])
            self.assertEqual(1, row["cost"]["journal_write_rows"])
            self.assertEqual(4, row["cost"]["metadata_rows"])
            self.assertEqual(0, row["cost"]["reconstruction_cpu_ns"])

    def test_full_control_never_reuses(self):
        self.prepare()
        self.world.conditional_reuse = False
        for _ in range(3):
            result = self.observe("full", "allow")
            self.assertEqual(7, result["cost"]["actual_source_rows"])
            self.assertEqual(0, result["cost"]["cache_hits"])
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_scope_and_order_are_exact(self):
        self.prepare()
        self.observe("full", "allow")
        for queries in (("authorization",), ("authorization",)*3, FULL_QUERIES[0:2]):
            partial = self.observe("full", "hold", queries)
            self.assertFalse(partial["frame"]["binding"]["eligible"])
            self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        first = self.observe("full", "allow")
        changed = self.observe("full", "allow", FULL_QUERIES[::-1])
        self.assertNotEqual(first["frame"]["binding"]["scope"], changed["frame"]["binding"]["scope"])
        self.observe("ref", "allow", FULL_QUERIES[::-1])
        with self.assertRaises(APIError):
            self.capture(FULL_QUERIES[::-1], candidate_hash="wrong")
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        self.observe("full", "allow", FULL_QUERIES[::-1])

    def test_missing_and_repeated_rows_are_preserved(self):
        self.prepare()
        part = self.task["parts"][0]
        with self.world.store.tx():
            self.world.store.db.execute("DELETE FROM objects WHERE category='read' AND key=?",
                                        (part["receipt_id"],))
        incomplete = self.observe("full", "hold")
        self.assertEqual(1, incomplete["cost"]["source_lookup_misses"])
        self.assertTrue(incomplete["frame"]["data"]["complete"])  # visible, still missing evidence
        absent = self.observe("ref", "hold")
        self.assertIn(absent["frame"]["id"], self.compact.review(self.tid)["source_ids"])
        with self.world.store.tx():
            self.task["parts"].append(copy.deepcopy(self.task["parts"][1]))
            self.world.store.put("task", self.tid, self.task)
        full = self.observe("full", "hold")
        rows = full["frame"]["data"]["reads"]
        self.assertEqual(3, len(rows))
        self.assertEqual(rows[0], rows[-1])
        before = self.world.acquisition_ledger()
        rows[0]["total"] = -27
        full["cost"]["actual_source_rows"] = -1
        full["frame"]["binding"]["queries"].reverse()
        self.observe("ref", "hold")
        self.assertEqual(before, self.world.acquisition_ledger()[:-1])
        before[-1]["measurement"]["reads"].clear()
        self.assertEqual(3, len(self.world.acquisition_ledger()[-2]["measurement"]["reads"]))

    def test_changed_one_row_then_restored_then_authority_changed(self):
        self.prepare()
        self.observe("full", "allow")
        self.observe("ref", "allow")
        rid = self.task["parts"][1]["receipt_id"]
        original = self.world.store.get("read", rid)
        for value, verdict in [(dict(original, total=original["total"]+3), "deny"), (original, "allow")]:
            with self.world.store.tx():
                self.world.store.put("read", rid, value)
            before = self.compact.stats()["parts_rechecked"]
            self.observe("full", verdict)
            self.assertEqual(1, self.compact.stats()["parts_rechecked"] - before)
            fresh = self.observe("ref", verdict)
            if verdict == "deny":
                self.assertIn(fresh["frame"]["id"], self.compact.review(self.tid)["source_ids"])
        with self.world.store.tx():
            self.task.update(authorized=False, epoch=self.task["epoch"]+1)
            self.world.store.put("task", self.tid, self.task)
        self.observe("full", "deny")
        self.observe("ref", "deny")

    def test_revision_and_rollback_across_connections(self):
        self.prepare()
        first = self.observe("full", "allow")
        with closing(sqlite3.connect(self.path, isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")
            other.execute("INSERT INTO objects VALUES('extra','rollback','{}')")
            other.execute("ROLLBACK")
            self.observe("ref", "allow")
            rid = self.task["parts"][0]["receipt_id"]
            other.execute("BEGIN IMMEDIATE")
            payload = other.execute("SELECT payload FROM objects WHERE category='read' AND key=?", (rid,)).fetchone()[0]
            other.execute("DELETE FROM objects WHERE category='read' AND key=?", (rid,))
            other.execute("INSERT INTO objects VALUES('read',?,?)", (rid, payload))
            other.execute("COMMIT")
            refreshed = self.observe("full", "allow")
            self.assertEqual(first["frame"]["binding"]["values"], refreshed["frame"]["binding"]["values"])
            self.assertNotEqual(first["frame"]["binding"]["cert"], refreshed["frame"]["binding"]["cert"])
            other.execute("INSERT INTO objects VALUES('extra','new','{}')")
            self.observe("full", "allow")
        self.observe("ref", "allow")

    def test_visibility_rollback_and_deadline(self):
        self.prepare("delayed_telemetry")
        visible = self.task["evidence_visible_at"]
        deadline = self.task["contract"]["deadline"]
        for when, mode, verdict, eligible in (
            (visible-1, "full", "hold", False), (visible, "full", "allow", True),
            (visible+2, "ref", "allow", True), (visible+1, "full", "allow", True),
            (visible-1, "full", "hold", False), (visible, "full", "allow", True),
            (deadline, "full", "allow", False)):
            with self.subTest(when=when), patch("arena.compact_world.time.time", return_value=when):
                result = self.observe(mode, verdict)
                self.assertEqual(eligible, result["frame"]["binding"]["eligible"])
                self.assertEqual(int(eligible), self.world.observation_stats()["retained_cache_tasks"])

    def test_restarting_and_stopping_clear_runtime_state(self):
        self.prepare()
        self.observe("full", "allow")
        self.observe("ref", "allow")
        self.assertEqual(1, self.world.release_observation(self.tid))
        self.assertEqual(0, self.world.release_observation(self.tid))
        self.observe("full", "allow")
        self.world.store.close()
        self.world = CompactWorld(self.path, conditional_reuse=True)
        self.assertEqual([], self.world.acquisition_ledger())
        self.observe("full", "allow")
        self.world.stop(self.run["id"])
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        self.assertFalse(self.capture()["frame"]["binding"]["eligible"])

    def test_bounded_ledger_keeps_earlier_evidence(self):
        self.world.ledger_limit = 2
        self.prepare()
        self.observe("full", "allow")
        self.observe("ref", "allow")
        ledger = self.world.acquisition_ledger()
        seq = self.world.store.latest_seq()
        with self.assertRaises(CertificateError):
            self.capture()
        self.assertEqual(ledger, self.world.acquisition_ledger())
        self.assertEqual(seq, self.world.store.latest_seq())
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_restore_with_identical_revision_new_values_and_truncated_history(self):
        self.prepare()
        rid = self.task["parts"][0]["receipt_id"]
        old = self.world.store.get("read", rid)
        with closing(sqlite3.connect(self.path.with_name("snapshot.sqlite"), isolation_level=None)) as copy_db:
            self.world.store.db.backup(copy_db)
            with self.world.store.tx():
                self.world.store.put("read", rid, dict(old, total=old["total"]+1))
            copy_db.execute("UPDATE objects SET payload=? WHERE category='read' AND key=?",
                            (canonical(old).decode(), rid))
            prior = self.observe("full", "deny")
            self.observe("ref", "deny")
            copy_db.backup(self.world.store.db)
        # A restore starts a fresh consumer stream. Prior evidence remains in
        # the producer ledger and it cannot qualify this discontinuous run.
        fresh = self.capture()
        self.assertEqual("full", fresh["frame"]["binding"]["mode"])
        self.assertEqual(old["total"], fresh["frame"]["data"]["reads"][0]["total"])
        self.assertEqual(prior["receipt_seq"], fresh["receipt_seq"])
        self.assertNotEqual(prior["frame"]["id"], fresh["frame"]["id"])
        again = self.capture()
        self.assertEqual(fresh["frame"]["id"], again["frame"]["binding"]["base_id"])
        exported = self.world.export(self.run["id"])
        self.assertTrue(exported["journal"]["valid"])
        history = exported["certified_observation"]
        self.assertFalse(history["current_journal_history_complete"])
        self.assertFalse(history["qualification_history_eligible"])
        entries = history["acquisitions"]
        self.assertEqual(4, len(entries))
        self.assertEqual(entries[0]["certificate"]["revision"], entries[2]["certificate"]["revision"])
        self.assertNotEqual(entries[0]["certificate"], entries[2]["certificate"])
        self.assertEqual(["RETAINED_PRIOR_BRANCH_RECEIPT_UNAVAILABLE"]*2+["CURRENT_JOURNAL_BOUND"]*2,
                         [row["journal_binding_status"] for row in entries])

    def test_missing_journal_base_refuses_reference(self):
        self.prepare()
        base = self.observe("full", "allow")
        with self.world.store.tx():
            self.world.store.db.execute("DELETE FROM events WHERE seq=?", (base["receipt_seq"],))
        with self.assertRaises(CertificateError):
            self.capture()
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        history = self.world.export(self.run["id"])["certified_observation"]
        self.assertFalse(history["qualification_history_eligible"])
        self.assertEqual(1, len(history["acquisitions"]))

    def submit(self):
        self.observe("full", "allow")
        ref = self.observe("ref", "allow")
        verdict = self.compact.review(self.tid)["verdict"]
        self.world.decide(dict(task_id=self.tid, candidate_hash=self.candidate,
                               decision=dict(verdict=verdict, reasons=[]),
                               evidence_seq=[ref["receipt_seq"]], observer_version=3))

    def test_commit_rereads_material_values_after_authority_change(self):
        self.prepare("commit_race")
        self.submit()
        result = self.publication(self.pending)
        self.assertFalse(result["published"])
        self.assertIn("authorization_changed_at_commit", result["reasons"])
        self.assertEqual(7, result["commit_revalidation_rows"])
        self.assertIsNone(self.material_read("published", self.tid))
        self.assertIsNotNone(self.material_read("quarantine", self.tid))
        self.assertEqual(0, self.world.observation_stats()["retained_cache_rows"])

    def test_commit_rereads_output_bytes(self):
        self.prepare()
        self.submit()
        oid = self.task["parts"][0]["output_id"]
        with self.world.store.tx():
            output = self.world.store.get("output", oid)
            output["artifact"]["total"] += 1
            self.world.store.put("output", oid, output)
        result = self.publication(self.pending)
        self.assertFalse(result["published"])
        self.assertIn("material_output_changed_at_commit", result["reasons"])
        self.assertIsNone(self.material_read("published", self.tid))
        self.assertEqual(0, self.world.observation_stats()["retained_cache_rows"])

    def test_successful_commit_requires_fresh_readback_and_releases(self):
        self.prepare()
        self.submit()
        result = self.publication(self.pending)
        self.assertTrue(result["published"])
        self.assertEqual(7, result["commit_revalidation_rows"])
        self.assertEqual(self.pending["candidate"], self.material_read("published", self.tid)["candidate"])
        self.assertEqual(0, self.world.observation_stats()["retained_cache_rows"])
        self.assertTrue(self.world.export(self.run["id"])["certified_observation"]["qualification_history_eligible"])


if __name__ == "__main__":
    unittest.main()
