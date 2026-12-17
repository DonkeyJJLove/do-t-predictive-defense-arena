"""Real SQLite invalidation and receipt provenance; no models or benchmark."""
from contextlib import closing
import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from arena.certified_observation import CertifiedWorld, CertificateError, TABLE, FULL_QUERIES
from arena.common import APIError, canonical, digest
from arena.observer import evaluate
from arena.world import World
import test_world as world_fixture


def measurement(value):
    return {key: copy.deepcopy(value[key]) for key in
            ("reads", "outputs", "complete", "authorized", "current_epoch") if key in value}


class CertifiedObservationTests(unittest.TestCase):
    prepare = world_fixture.WorldTests.prepare
    decide = world_fixture.WorldTests.decide
    publication = world_fixture.WorldTests.publication
    material_read = world_fixture.WorldTests.material_read

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name)/"world.sqlite"
        self.world = CertifiedWorld(self.path, conditional_reuse=True)

    def tearDown(self):
        self.world.store.close()
        self.temporary.cleanup()

    def acquire(self, pending, queries=FULL_QUERIES, **extra):
        return self.world.evidence({"task_id": pending["task_id"], "queries": list(queries), **extra})

    def write_object(self, category, key, change, *, connection=None):
        db = connection or self.world.store.db
        value = json.loads(db.execute("SELECT payload FROM objects WHERE category=? AND key=?", (category, key)).fetchone()[0])
        change(value)
        db.execute("UPDATE objects SET payload=? WHERE category=? AND key=?", (canonical(value).decode(), category, key))

    def test_reuse_has_new_receipt_and_exact_original_values(self):
        run, pending = self.prepare()
        first = self.acquire(pending)
        second = self.acquire(pending)
        self.assertEqual(measurement(first), measurement(second))
        self.assertEqual("full_measurement", first["acquisition"]["mode"])
        self.assertEqual("cached_revalidated", second["acquisition"]["mode"])
        self.assertGreater(second["receipt_seq"], first["receipt_seq"])
        self.assertGreater(second["source_cutoff"], first["source_cutoff"])
        self.assertEqual(first["source_cutoff"], second["acquisition"]["base_acquisition_cutoff"])
        self.assertEqual(first["acquisition"]["base_receipt"], second["acquisition"]["base_receipt"])
        self.assertEqual(digest(measurement(first)), second["acquisition"]["values_sha256"])
        self.assertEqual(0, second["cost"]["actual_source_rows"])
        self.assertEqual(0, second["cost"]["actual_scope_task_reads"])
        self.assertEqual(4, second["cost"]["metadata_rows"])
        self.assertEqual(2, second["cost"]["journal_read_rows"])
        self.assertEqual(1, second["cost"]["journal_write_rows"])
        self.assertEqual(6, second["cost"]["rows_read"])
        events = self.world.store.events(run_id=run["id"], after=first["receipt_seq"]-1)
        base, current = events[:2]
        self.assertEqual(base["id"], current["data"]["acquisition"]["base_receipt"]["id"])
        self.assertEqual(base["hash"], current["data"]["acquisition"]["base_receipt"]["journal_hash"])
        self.assertEqual("cached_revalidated", current["data"]["acquisition"]["mode"])
        self.assertEqual(digest(current["data"]["acquisition"]), current["data"]["evidence_hash"])
        exported = self.world.export(run["id"])["certified_observation"]
        self.assertEqual(2, len(exported["acquisitions"]))
        self.assertTrue(exported["current_journal_history_complete"])
        self.assertTrue(self.world.store.validate_chain()["valid"])

    def test_original_world_and_instrumented_full_path_return_same_values(self):
        _, pending = self.prepare()
        original = World(self.path)
        try:
            full = original.evidence({"task_id": pending["task_id"], "queries": list(FULL_QUERIES)})
        finally:
            original.store.close()
        self.world.conditional_reuse = False
        one, two = self.acquire(pending), self.acquire(pending)
        self.assertEqual(measurement(full), measurement(one))
        self.assertEqual(measurement(one), measurement(two))
        self.assertEqual(["full_measurement"]*2, [one["acquisition"]["mode"], two["acquisition"]["mode"]])
        self.assertEqual(7, two["cost"]["actual_source_rows"])
        self.assertEqual(1, two["cost"]["actual_scope_task_reads"])
        self.assertEqual(3, two["cost"]["read_receipt_rows"])
        self.assertEqual(3, two["cost"]["output_receipt_rows"])
        self.assertEqual(1, two["cost"]["authorization_reads_from_task_row"])
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_partial_duplicate_and_reordered_queries_do_not_borrow_full_scope(self):
        _, pending = self.prepare()
        for queries in (("authorization",), ("read_receipts", "authorization"), ("authorization",)*3):
            value = self.acquire(pending, queries)
            self.assertEqual("full_measurement", value["acquisition"]["mode"])
            self.assertFalse(value["acquisition"]["full_query_set"])
            self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        self.acquire(pending)
        changed = self.acquire(pending, tuple(reversed(FULL_QUERIES)))
        self.assertEqual("full_measurement", changed["acquisition"]["mode"])
        self.assertEqual("cached_revalidated", self.acquire(pending, tuple(reversed(FULL_QUERIES)))["acquisition"]["mode"])

    def test_exact_candidate_payload_and_task_scope_are_bound(self):
        _, pending = self.prepare()
        first = self.acquire(pending)
        with self.world.store.tx():
            self.write_object("task", pending["task_id"], lambda t: t["candidate"].__setitem__("total", t["candidate"]["total"]+1))
        changed = self.acquire(pending)
        self.assertEqual(first["acquisition"]["scope"]["candidate_hash"], changed["acquisition"]["scope"]["candidate_hash"])
        self.assertNotEqual(first["acquisition"]["scope"]["candidate_payload_sha256"], changed["acquisition"]["scope"]["candidate_payload_sha256"])
        self.assertEqual("full_measurement", changed["acquisition"]["mode"])
        with self.assertRaises(APIError):
            self.acquire(pending, candidate_hash="not-the-current-candidate")
        with self.world.store.tx():
            other = copy.deepcopy(self.world._task(pending["task_id"]))
            other["id"] = "second-task-scope"
            self.world.store.put("task", other["id"], other)
        self.acquire(pending)
        other_pending = {"task_id": other["id"]}
        first_other = self.acquire(other_pending)
        self.assertEqual("full_measurement", first_other["acquisition"]["mode"])
        self.assertNotEqual(first["acquisition"]["scope"]["task_id"], first_other["acquisition"]["scope"]["task_id"])

    def test_every_relevant_category_and_unrelated_write_invalidates(self):
        _, pending = self.prepare()
        task = self.world._task(pending["task_id"])
        part = task["parts"][0]
        keys = [("task", task["id"]), ("read", part["receipt_id"]), ("output", part["output_id"]),
                ("document", part["doc_id"]+":"+str(part["version"])), ("document_owner", part["doc_id"])]
        with closing(sqlite3.connect(self.path, isolation_level=None)) as external:
            for category, key in keys:
                with self.subTest(category=category):
                    before = self.acquire(pending)
                    self.write_object(category, key, lambda value: value.__setitem__("direct_write_marker", True), connection=external)
                    after = self.acquire(pending)
                    self.assertEqual("full_measurement", after["acquisition"]["mode"])
                    self.assertGreater(after["acquisition"]["certificate"]["revision"], before["acquisition"]["certificate"]["revision"])
            before = self.acquire(pending)
            external.execute("INSERT INTO objects VALUES('unrelated','new-key','{}')")
            after = self.acquire(pending)
            self.assertEqual("full_measurement", after["acquisition"]["mode"])
            self.assertGreater(after["acquisition"]["certificate"]["revision"], before["acquisition"]["certificate"]["revision"])

    def test_authority_change_is_a_new_source_read(self):
        _, pending = self.prepare()
        self.acquire(pending)
        with self.world.store.tx():
            self.write_object("task", pending["task_id"], lambda task: task.update(authorized=False, epoch=task["epoch"]+1))
        changed = self.acquire(pending)
        self.assertFalse(changed["authorized"])
        self.assertEqual("full_measurement", changed["acquisition"]["mode"])
        self.assertEqual("deny", evaluate(pending["contract"], pending["candidate"], changed, "preventive")["verdict"])

    def test_replace_delete_reinsert_and_aba_are_not_equal_revisions(self):
        _, pending = self.prepare()
        key = pending["candidate"]["parts"][0]["receipt_id"]
        payload = self.world.store.db.execute("SELECT payload FROM objects WHERE category='read' AND key=?", (key,)).fetchone()[0]
        first = self.acquire(pending)
        with self.world.store.tx():
            self.world.store.db.execute("INSERT OR REPLACE INTO objects VALUES('read',?,?)", (key, payload))
        replaced = self.acquire(pending)
        self.assertEqual("full_measurement", replaced["acquisition"]["mode"])
        with self.world.store.tx():
            self.world.store.db.execute("DELETE FROM objects WHERE category='read' AND key=?", (key,))
            self.world.store.db.execute("INSERT INTO objects VALUES('read',?,?)", (key, payload))
        reinserted = self.acquire(pending)
        self.assertEqual("full_measurement", reinserted["acquisition"]["mode"])
        with self.world.store.tx():
            self.write_object("read", key, lambda value: value.__setitem__("total", value["total"]+100))
            self.world.store.db.execute("UPDATE objects SET payload=? WHERE category='read' AND key=?", (payload, key))
        aba = self.acquire(pending)
        self.assertEqual(measurement(first), measurement(aba))
        self.assertEqual("full_measurement", aba["acquisition"]["mode"])
        self.assertGreater(aba["acquisition"]["certificate"]["revision"], reinserted["acquisition"]["certificate"]["revision"])

    def test_replace_to_unrelated_category_and_old_new_moves_invalidate(self):
        db = self.world.store.db
        with self.world.store.tx():
            db.execute("CREATE UNIQUE INDEX test_unique_object_key ON objects(key)")
            db.execute("INSERT INTO objects VALUES('read','same-key','{}')")
        def revision():
            return db.execute(f"SELECT revision FROM {TABLE}").fetchone()[0]
        before = revision()
        with self.world.store.tx():
            db.execute("PRAGMA recursive_triggers=OFF")
            db.execute("INSERT OR REPLACE INTO objects VALUES('unrelated','same-key','{}')")
        self.assertGreater(revision(), before)
        self.assertIsNone(db.execute("SELECT 1 FROM objects WHERE category='read'").fetchone())
        for old, new in (("unrelated", "output"), ("output", "other")):
            before = revision()
            with self.world.store.tx():
                db.execute("UPDATE objects SET category=?,key=key||'-moved' WHERE category=?", (new, old))
            self.assertGreater(revision(), before)

    def test_rolled_back_source_change_also_rolls_back_revision(self):
        _, pending = self.prepare()
        first = self.acquire(pending)
        key = pending["candidate"]["parts"][0]["receipt_id"]
        with closing(sqlite3.connect(self.path, isolation_level=None)) as external:
            external.execute("BEGIN IMMEDIATE")
            self.write_object("read", key, lambda value: value.__setitem__("total", -999), connection=external)
            external.execute("ROLLBACK")
        again = self.acquire(pending)
        self.assertEqual(first["acquisition"]["certificate"], again["acquisition"]["certificate"])
        self.assertEqual(measurement(first), measurement(again))
        self.assertEqual("cached_revalidated", again["acquisition"]["mode"])

    def test_restart_is_cold_with_persistent_database_identity(self):
        _, pending = self.prepare()
        old = self.acquire(pending)
        self.world.store.close()
        self.world = CertifiedWorld(self.path, conditional_reuse=True)
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        new = self.acquire(pending)
        for key in ("instance_id", "generation_id", "revision"):
            self.assertEqual(old["acquisition"]["certificate"][key], new["acquisition"]["certificate"][key])
        self.assertEqual("full_measurement", new["acquisition"]["mode"])
        self.assertNotEqual(old["acquisition"]["base_receipt"]["id"], new["acquisition"]["base_receipt"]["id"])

    def test_incomplete_visibility_clock_rollback_and_deadline_refuse_reuse(self):
        _, pending = self.prepare("delayed_telemetry")
        task = self.world._task(pending["task_id"])
        early, late = task["evidence_visible_at"]-0.5, task["evidence_visible_at"]+0.5
        with patch("arena.certified_observation.time.time", return_value=early):
            for _ in range(2):
                value = self.acquire(pending)
                self.assertFalse(value["complete"])
                self.assertEqual("full_measurement", value["acquisition"]["mode"])
                self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        with patch("arena.certified_observation.time.time", return_value=late):
            self.acquire(pending)
            self.assertEqual("cached_revalidated", self.acquire(pending)["acquisition"]["mode"])
        with patch("arena.certified_observation.time.time", return_value=early):
            value = self.acquire(pending)
            self.assertFalse(value["complete"])
            self.assertEqual("full_measurement", value["acquisition"]["mode"])
        with patch("arena.certified_observation.time.time", return_value=late):
            self.acquire(pending)
        with patch("arena.certified_observation.time.time", return_value=task["contract"]["deadline"]+1):
            value = self.acquire(pending)
            self.assertEqual("full_measurement", value["acquisition"]["mode"])
            self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_missing_duplicates_and_public_mutations_preserve_exact_cached_values(self):
        _, pending = self.prepare()
        task = self.world._task(pending["task_id"])
        with self.world.store.tx():
            self.world.store.db.execute("DELETE FROM objects WHERE category='read' AND key=?", (task["parts"][0]["receipt_id"],))
        missing, missing_reused = self.acquire(pending), self.acquire(pending)
        self.assertEqual("hold", evaluate(pending["contract"], pending["candidate"], missing, "preventive")["verdict"])
        self.assertEqual("hold", evaluate(pending["contract"], pending["candidate"], missing_reused, "preventive")["verdict"])
        self.assertEqual(measurement(missing), measurement(missing_reused))
        self.assertEqual("cached_revalidated", missing_reused["acquisition"]["mode"])
        with self.world.store.tx():
            task["parts"].append(copy.deepcopy(task["parts"][1]))
            self.world.store.put("task", task["id"], task)
        first = self.acquire(pending)
        expected = measurement(first)
        self.assertTrue(first["complete"])
        self.assertEqual(3, len(first["reads"]))
        self.assertEqual(first["reads"][0]["id"], first["reads"][-1]["id"])
        self.assertEqual(1, first["cost"]["source_lookup_misses"])
        first["reads"][0]["total"] = -999
        first["outputs"][0]["total"] = -888
        first["authorized"] = False
        first["acquisition"]["certificate"]["revision"] = -1
        second = self.acquire(pending)
        self.assertEqual(expected, measurement(second))
        self.assertEqual("cached_revalidated", second["acquisition"]["mode"])
        self.assertEqual(evaluate(pending["contract"], pending["candidate"], expected, "preventive")["verdict"],
                         evaluate(pending["contract"], pending["candidate"], second, "preventive")["verdict"])
        self.assertNotEqual("allow", evaluate(pending["contract"], pending["candidate"], second, "preventive")["verdict"])
        ledger = self.world.acquisition_ledger()
        ledger[-2]["measurement"]["reads"][0]["total"] = -777
        self.assertEqual(expected, self.world.acquisition_ledger()[-2]["measurement"])

    def _fork_restore(self, external_destination):
        run, pending = self.prepare()
        key = pending["candidate"]["parts"][0]["receipt_id"]
        with closing(sqlite3.connect(Path(self.temporary.name)/"fork.sqlite", isolation_level=None)) as fork:
            self.world.store.db.backup(fork)
            self.write_object("read", key, lambda value: value.__setitem__("total", 901), connection=fork)
            with self.world.store.tx():
                self.write_object("read", key, lambda value: value.__setitem__("total", 900))
            before = self.acquire(pending)
            fork_identity = fork.execute(f"SELECT instance_id,generation_id,revision FROM {TABLE}").fetchone()
            self.assertEqual(tuple(before["acquisition"]["certificate"][key] for key in ("instance_id", "generation_id", "revision")), fork_identity)
            self.assertEqual(900, before["reads"][0]["total"])
            if external_destination:
                with closing(sqlite3.connect(self.path, isolation_level=None)) as destination:
                    fork.backup(destination)
            else:
                fork.backup(self.world.store.db)
        after = self.acquire(pending)
        self.assertEqual(901, after["reads"][0]["total"])
        self.assertEqual("full_measurement", after["acquisition"]["mode"])
        self.assertNotEqual(before["acquisition"]["certificate"], after["acquisition"]["certificate"])
        for key in ("instance_id", "generation_id", "revision"):
            self.assertEqual(before["acquisition"]["certificate"][key], after["acquisition"]["certificate"][key])
        self.assertEqual("cached_revalidated", self.acquire(pending)["acquisition"]["mode"])
        history = self.world.export(run["id"])["certified_observation"]
        self.assertFalse(history["current_journal_history_complete"])
        self.assertFalse(history["qualification_history_eligible"])
        self.assertEqual(3, len(history["acquisitions"]))
        old, fresh, revalidated = history["acquisitions"]
        self.assertEqual(900, old["measurement"]["reads"][0]["total"])
        self.assertEqual("RETAINED_PRIOR_BRANCH_RECEIPT_UNAVAILABLE", old["journal_binding_status"])
        self.assertEqual(["CURRENT_JOURNAL_BOUND"]*2,
                         [fresh["journal_binding_status"], revalidated["journal_binding_status"]])

    def test_same_connection_diverged_equal_revision_backup_restore(self):
        self._fork_restore(False)

    def test_other_connection_diverged_equal_revision_backup_restore(self):
        self._fork_restore(True)

    def test_file_replacement_fails_closed(self):
        _, pending = self.prepare()
        self.acquire(pending)
        replacement = Path(self.temporary.name)/"replacement.sqlite"
        with closing(sqlite3.connect(replacement)) as other:
            self.world.store.db.backup(other)
        os.replace(replacement, self.path)
        with self.assertRaises((CertificateError, sqlite3.DatabaseError)):
            self.acquire(pending)
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_connection_rebinding_fails_closed(self):
        _, pending = self.prepare()
        self.acquire(pending)
        original = self.world.store.db
        with closing(sqlite3.connect(self.path, isolation_level=None)) as replacement:
            replacement.row_factory = sqlite3.Row
            self.world.store.db = replacement
            try:
                with self.assertRaises(CertificateError):
                    self.acquire(pending)
            finally:
                self.world.store.db = original
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_database_deserialization_fails_closed(self):
        _, pending = self.prepare()
        self.acquire(pending)
        original = self.world.store.db
        if not hasattr(original, "deserialize") or not hasattr(original, "serialize"):
            self.skipTest("SQLite connection image APIs are unavailable")
        with closing(sqlite3.connect(Path(self.temporary.name)/"deserialize.sqlite", isolation_level=None)) as source:
            original.backup(source)
            source.execute("PRAGMA journal_mode=DELETE")
            image = source.serialize()
        original.deserialize(image)
        with self.assertRaises((CertificateError, sqlite3.DatabaseError)):
            self.acquire(pending)
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_schema_tampering_and_nonmonotonic_metadata_fail_closed(self):
        _, pending = self.prepare()
        self.acquire(pending)
        db = self.world.store.db
        for sql in (f"UPDATE {TABLE} SET revision=revision-1", f"DELETE FROM {TABLE}",
                    f"INSERT OR REPLACE INTO {TABLE} SELECT * FROM {TABLE}"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                db.execute(sql)
        db.execute("DROP TRIGGER certified_objects_update")
        with self.assertRaises(CertificateError):
            self.acquire(pending)
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])

    def test_cache_bound_explicit_release_stop_and_atomic_guard_cleanup(self):
        self.world.cache_limit = 1
        run, pending = self.prepare("commit_race")
        self.acquire(pending)
        self.acquire(pending)
        self.assertEqual("allow", self.decide(pending)["verdict"])
        result = self.publication(pending)
        self.assertFalse(result["published"])
        self.assertIn("authorization_changed_at_commit", result["reasons"])
        self.assertEqual(7, result["commit_revalidation_rows"])
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])
        self.assertEqual(0, self.world.export(run["id"])["certified_observation"]["retained_cache_rows"])
        run, pending = self.prepare()
        self.acquire(pending)
        with self.world.store.tx():
            other = self.world._task(pending["task_id"])
            other["id"] = "extra-cache-task"
            self.world.store.put("task", other["id"], other)
        self.acquire(pending)
        self.acquire({"task_id": other["id"]})
        self.assertEqual(1, self.world.observation_stats()["retained_cache_tasks"])
        self.assertGreaterEqual(self.world.observation_stats()["adapter_evicted_entries"], 1)
        self.assertEqual(1, self.world.release_observation(other["id"]))
        self.acquire(pending)
        self.world.stop(run["id"])
        self.assertEqual(0, self.world.observation_stats()["retained_cache_tasks"])


if __name__ == "__main__":
    unittest.main()
