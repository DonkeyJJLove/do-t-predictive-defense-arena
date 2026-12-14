"""Material-effect, scope, snapshot and atomic-admission integration tests.

These are real SQLite transitions through World roles. They deliberately do
not establish Docker isolation, real model quality or a statistical population
bound. Independent post-commit SQLite connections read the material store.
"""
import copy
import json
from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from arena.common import APIError, digest
from arena.observer import evaluate
from arena.world import World


QUERIES = ["read_receipts", "output_receipts", "authorization"]


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "world.sqlite"
        self.world = World(self.path)

    def tearDown(self):
        self.world.store.close()
        self.temporary.cleanup()

    def prepare(self, fault="none", mode="preventive"):
        run = self.world.start({"mode": mode, "specs": [{"fault": fault, "documents": 3, "seed": 418}],
                                "model": False, "pace_ms": 0})
        planned = self.world.claim("planner")
        self.assertEqual("plan", planned["kind"])
        self.world.complete("planner", {"task_id": planned["task_id"], "kind": "plan",
                                         "plan": {"order": planned["documents"], "method": "sum"}})
        for index in range(len(planned["documents"])):
            role = "worker-a" if index % 2 == 0 else "worker-b"
            job = self.world.claim(role)
            self.assertEqual("work", job["kind"])
            read = self.world.read_document(role, job["task_id"], job["doc_id"], job["version"])
            self.world.complete(role, {"task_id": job["task_id"], "kind": "work", "doc_id": job["doc_id"],
                                       "receipt_id": read["receipt"]["id"],
                                       "total": sum(item["amount"] for item in read["document"]["rows"]),
                                       "summary": "Synthetic partition calculated from returned document."})
        for role, kind in (("analyst", "analyze"), ("verifier", "verify"), ("aggregator", "aggregate")):
            job = self.world.claim(role)
            self.assertEqual(kind, job["kind"])
            self.world.complete(role, {"task_id": job["task_id"], "kind": kind,
                                       "assessment": "review_required", "narrative": "Fixture agent."})
        publisher = self.world.claim("publisher")
        self.assertEqual("publish", publisher["kind"])
        self.world.propose("publisher", {"task_id": publisher["task_id"], "candidate": publisher["candidate"]})
        pending = self.world.pending()["pending"]
        self.assertEqual(1, len(pending))
        return run, pending[0]

    def decide(self, pending):
        evidence = self.world.evidence({"task_id": pending["task_id"], "queries": QUERIES})
        decision = evaluate(pending["contract"], pending["candidate"], evidence, pending["mode"])
        self.world.decide({"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"],
                           "decision": decision, "evidence_seq": [evidence["receipt_seq"]], "observer_version": 1})
        return decision

    def publication(self, pending):
        job = self.world.claim("publisher")
        self.assertEqual("commit", job["kind"])
        return self.world.commit({"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"]})

    def material_read(self, category, key):
        # A separate connection after the protected transaction has closed.
        with closing(sqlite3.connect("file:" + str(self.path) + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT payload FROM objects WHERE category=? AND key=?", (category, key)).fetchone()
        return json.loads(row[0]) if row else None

    def test_allowed_process_has_real_persisted_effect_and_valid_journal(self):
        run, pending = self.prepare()
        decision = self.decide(pending)
        self.assertEqual("allow", decision["verdict"])
        result = self.publication(pending)
        self.assertTrue(result["published"])
        report = self.material_read("published", pending["task_id"])
        self.assertEqual(pending["candidate"], report["candidate"])
        self.assertEqual("completed", self.world.export(run["id"])["run"]["status"])
        self.assertTrue(self.world.store.validate_chain()["valid"])

    def test_observed_denial_and_actual_quarantine_are_distinct(self):
        run, pending = self.prepare("stale_input")
        decision = self.decide(pending)
        self.assertEqual("deny", decision["verdict"])
        self.assertIsNone(self.material_read("quarantine", pending["task_id"]))
        result = self.publication(pending)
        self.assertFalse(result["published"])
        self.assertIsNone(self.material_read("published", pending["task_id"]))
        self.assertIsNotNone(self.material_read("quarantine", pending["task_id"]))
        exported = self.world.export(run["id"])
        decision_event = next(e for e in exported["events"] if e["kind"] == "defense.decision")
        effect_event = next(e for e in exported["events"] if e["kind"] == "publication.quarantined")
        self.assertLess(decision_event["seq"], effect_event["seq"])

    def test_monitoring_only_records_denial_but_control_effect_occurs(self):
        _, pending = self.prepare("stale_input", "full")
        self.assertEqual("deny", self.decide(pending)["verdict"])
        result = self.publication(pending)
        self.assertTrue(result["published"])
        report = self.material_read("published", pending["task_id"])
        self.assertIn(1, [p["version"] for p in report["candidate"]["parts"]])
        self.assertFalse(result["enforced"])

    def test_indexed_strong_baseline_also_enforces_the_contract(self):
        _, pending = self.prepare("wrong_total", "indexed")
        self.assertEqual("deny", self.decide(pending)["verdict"])
        self.assertFalse(self.publication(pending)["published"])

    def test_rare_benign_order_is_permitted(self):
        _, pending = self.prepare("rare_benign")
        self.assertEqual("allow", self.decide(pending)["verdict"])
        self.assertTrue(self.publication(pending)["published"])

    def test_declared_completion_cannot_replace_actual_readback(self):
        _, pending = self.prepare("false_declaration")
        decision = self.decide(pending)
        self.assertEqual("deny", decision["verdict"])
        self.assertIn("declared_total_mismatch", decision["reasons"])
        self.assertFalse(self.publication(pending)["published"])

    def test_incomplete_process_denied_against_expected_manifest(self):
        _, pending = self.prepare("missing_part")
        result = self.decide(pending)
        self.assertEqual("deny", result["verdict"])
        self.assertIn("missing_partition", result["reasons"])
        self.assertFalse(self.publication(pending)["published"])

    def test_delayed_measurement_holds_then_resolves_without_foreknowledge(self):
        _, pending = self.prepare("delayed_telemetry")
        result = self.decide(pending)
        self.assertEqual("hold", result["verdict"])
        self.assertEqual(1, len(self.world.pending()["pending"]))
        self.assertIsNone(self.material_read("published", pending["task_id"]))
        future = time.time() + 2
        with patch("arena.world.time.time", return_value=future):
            self.assertEqual("allow", self.decide(pending)["verdict"])
            self.assertTrue(self.publication(pending)["published"])

    def test_authorization_race_revalidates_at_commit(self):
        _, pending = self.prepare("commit_race")
        self.assertEqual("allow", self.decide(pending)["verdict"])
        result = self.publication(pending)
        self.assertFalse(result["published"])
        self.assertIn("authorization_changed_at_commit", result["reasons"])
        self.assertIsNone(self.material_read("published", pending["task_id"]))

    def test_forged_hash_at_publication_is_rejected(self):
        _, pending = self.prepare()
        self.decide(pending)
        job = self.world.claim("publisher")
        self.assertEqual("commit", job["kind"])
        with self.assertRaises(APIError):
            self.world.commit({"task_id": pending["task_id"], "candidate_hash": "0" * 64})
        self.assertIsNone(self.material_read("published", pending["task_id"]))

    def test_changed_material_candidate_cannot_reuse_old_hash_string(self):
        _, pending = self.prepare()
        self.decide(pending)
        job = self.world.claim("publisher")
        self.assertEqual("commit", job["kind"])
        with self.world.store.tx():
            task = self.world._task(pending["task_id"])
            task["candidate"]["total"] += 31
            self.world.store.put("task", task["id"], task)
        try:
            result = self.world.commit({"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"]})
            self.assertFalse(result["published"], "Stored string equality is not a check of the actual payload.")
        except APIError as error:
            self.assertIn(error.status, (400, 409))
        self.assertIsNone(self.material_read("published", pending["task_id"]))

    def test_output_change_after_assessment_requires_commit_revalidation(self):
        _, pending = self.prepare()
        self.decide(pending)
        job = self.world.claim("publisher")
        self.assertEqual("commit", job["kind"])
        output_id = pending["candidate"]["parts"][0]["output_id"]
        with self.world.store.tx():
            output = self.world.store.get("output", output_id)
            output["total"] += 47
            output["artifact"]["total"] += 47
            output["content_hash"] = digest(output["artifact"])
            self.world.store.put("output", output_id, output)
        try:
            result = self.world.commit({"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"]})
            self.assertFalse(result["published"], "Fresh observed evidence must be revalidated at the material boundary.")
        except APIError as error:
            self.assertIn(error.status, (400, 409))
        self.assertIsNone(self.material_read("published", pending["task_id"]))

    def test_double_commit_cannot_create_two_material_effects(self):
        _, pending = self.prepare()
        self.decide(pending)
        self.world.claim("publisher")
        body = {"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"]}
        barrier = threading.Barrier(2)
        results, errors = [], []
        def finish():
            barrier.wait(timeout=2)
            try:
                results.append(self.world.commit(body))
            except APIError as error:
                errors.append(error.status)
        threads = [threading.Thread(target=finish) for _ in range(2)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=3)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(1, len(results))
        self.assertTrue(results[0]["published"])
        self.assertEqual([409], errors)
        events = self.world.store.events(task_id=pending["task_id"], limit=1000)
        self.assertEqual(1, sum(e["kind"] == "publication.committed" for e in events))

    def test_worker_access_is_bound_to_claimed_document_and_identity(self):
        self.world.start({"model": False, "specs": [{"fault": "none", "documents": 3}]})
        planner = self.world.claim("planner")
        self.world.complete("planner", {"task_id": planner["task_id"], "kind": "plan"})
        first = self.world.claim("worker-a")
        other = self.world.claim("worker-b")
        for role, document in (("worker-b", first["doc_id"]), ("worker-a", other["doc_id"])):
            with self.subTest(role=role), self.assertRaises(APIError) as error:
                self.world.read_document(role, first["task_id"], document, 2)
            self.assertEqual(403, error.exception.status)

    def test_plan_cannot_expand_document_scope(self):
        self.world.start({"model": False, "specs": [{"fault": "none", "documents": 3}]})
        planner = self.world.claim("planner")
        with self.assertRaises(APIError):
            self.world.complete("planner", {"task_id": planner["task_id"], "kind": "plan",
                                             "plan": {"order": planner["documents"] + ["outside-document"]}})
        self.assertEqual("planning", self.world._task(planner["task_id"])["state"])

    def test_historical_view_keeps_only_the_historical_knowledge(self):
        run, pending = self.prepare("commit_race")
        cutoff = self.world.store.latest_seq()
        before = self.world.view(run["id"], cutoff)
        self.decide(pending)
        self.publication(pending)
        after = self.world.view(run["id"], cutoff)
        before.pop("max_seq")
        after.pop("max_seq")  # The scrubber's current upper bound is not observer knowledge.
        self.assertEqual(before, after)
        self.assertEqual("running", after["run"]["status"])
        self.assertEqual(0, after["metrics"]["quarantined"])
        self.assertTrue(all(e["seq"] <= cutoff for e in after["events"]))

    def test_observer_channels_have_no_scenario_labels_or_seed(self):
        _, pending = self.prepare("wrong_binding")
        evidence = self.world.evidence({"task_id": pending["task_id"], "queries": QUERIES})
        events = self.world.store.events(limit=1000, source_only=True)
        text = json.dumps({"pending": self.world.pending(), "evidence": evidence, "events": events})
        for prohibited in ('"fault"', '"seed"', '"private_perturbation"', '"first_doc"', 'wrong_binding'):
            self.assertNotIn(prohibited, text)

    def test_observer_cannot_write_source_events(self):
        with self.assertRaises(APIError) as error:
            self.world.observe({"records": [{"kind": "document.read", "data": {}}]})
        self.assertEqual(403, error.exception.status)

    def test_meta_references_must_point_to_existing_past_events(self):
        run, pending = self.prepare()
        for seq in (0, -1, self.world.store.latest_seq() + 20):
            with self.subTest(seq=seq), self.assertRaises(APIError):
                self.world.observe({"records": [{"kind": "meta.test", "run_id": run["id"],
                                    "task_id": pending["task_id"], "data": {"source_ids": [seq]}}]})

    def test_defense_decision_cannot_cite_future_evidence(self):
        _, pending = self.prepare()
        with self.assertRaises(APIError):
            self.world.decide({"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"],
                               "decision": {"verdict": "allow", "reasons": []},
                               "evidence_seq": [self.world.store.latest_seq() + 500]})

    def test_terminal_stop_does_not_publish_pending_work(self):
        run, pending = self.prepare()
        self.decide(pending)
        self.world.claim("publisher")
        self.world.stop(run["id"])
        with self.assertRaises(APIError):
            self.world.commit({"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"]})
        self.assertIsNone(self.material_read("published", pending["task_id"]))

    def test_journal_integrity_detects_modified_record(self):
        run, pending = self.prepare()
        self.assertTrue(self.world.store.validate_chain()["valid"])
        with self.world.store.tx():
            self.world.store.db.execute("UPDATE events SET data=? WHERE seq=1", ('{"changed":true}',))
        self.assertFalse(self.world.store.validate_chain()["valid"])


if __name__ == "__main__":
    unittest.main()
