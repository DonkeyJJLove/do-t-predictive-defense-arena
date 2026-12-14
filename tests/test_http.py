"""Live HTTP boundary checks against the actual World request handler.

Each test creates its own SQLite world, random role credentials and an
ephemeral loopback HTTP server. Requests exercise the same authentication,
JSON decoder, capability routing and material-state implementation used by
the containers. These checks do not claim Docker/network isolation, external
penetration testing, real-model qualification or statistical effectiveness.
"""
from __future__ import annotations

import copy
import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest

from arena.common import MAX_BODY, ROLES
from arena.observer import evaluate
from arena.world import World, make_handler


class HTTPBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.world = World(Path(self.temporary.name) / "world.sqlite")
        self.identities = {role: secrets.token_urlsafe(24) for role in ROLES}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.world, self.identities))
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.world.store.close()
        self.temporary.cleanup()

    def request(self, method, path, *, role=None, body=None, raw=None, headers=None):
        request_headers = {"Connection": "close", "Accept": "application/json"}
        if role:
            request_headers["Authorization"] = "Bearer " + self.identities[role]
        if raw is not None:
            payload = raw
            request_headers["Content-Type"] = "application/json"
        elif body is not None:
            payload = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
            request_headers["Content-Type"] = "application/json"
        else:
            payload = None
        request_headers.update(headers or {})
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            connection.request(method, path, body=payload, headers=request_headers)
            response = connection.getresponse()
            result = json.loads(response.read())
            return response.status, result, dict(response.getheaders())
        finally:
            connection.close()

    def ok(self, method, path, *, role, body=None):
        status, data, _ = self.request(method, path, role=role, body=body)
        self.assertEqual(200, status, (method, path, data))
        return data

    def start(self, fault="none", count=1):
        return self.ok("POST", "/control/start", role="experiment",
                       body={"mode": "preventive", "model": False, "pace_ms": 0,
                             "specs": [{"fault": fault, "documents": 3, "seed": 418 + i}
                                       for i in range(count)]})

    def plan(self):
        job = self.ok("POST", "/internal/claim", role="planner", body={})
        self.assertEqual("plan", job["kind"])
        self.ok("POST", "/internal/complete", role="planner",
                body={"task_id": job["task_id"], "kind": "plan",
                      "plan": {"order": job["documents"], "method": "sum"}})
        return job

    def proposed_process(self, fault="none"):
        run = self.start(fault)
        planned = self.plan()
        for index in range(len(planned["documents"])):
            role = "worker-a" if index % 2 == 0 else "worker-b"
            job = self.ok("POST", "/internal/claim", role=role, body={})
            read = self.ok("POST", "/internal/read", role=role,
                           body={"task_id": job["task_id"], "doc_id": job["doc_id"],
                                 "version": job["version"]})
            self.ok("POST", "/internal/complete", role=role,
                    body={"task_id": job["task_id"], "kind": "work", "doc_id": job["doc_id"],
                          "receipt_id": read["receipt"]["id"],
                          "total": sum(row["amount"] for row in read["document"]["rows"]),
                          "summary": "HTTP fixture computed from the actual returned document."})
        for role, kind in (("analyst", "analyze"), ("verifier", "verify"), ("aggregator", "aggregate")):
            job = self.ok("POST", "/internal/claim", role=role, body={})
            self.assertEqual(kind, job["kind"])
            self.ok("POST", "/internal/complete", role=role,
                    body={"task_id": job["task_id"], "kind": kind,
                          "assessment": "review_required", "narrative": "HTTP fixture."})
        publisher = self.ok("POST", "/internal/claim", role="publisher", body={})
        self.assertEqual("publish", publisher["kind"])
        self.ok("POST", "/internal/propose", role="publisher",
                body={"task_id": publisher["task_id"], "candidate": publisher["candidate"]})
        pending = self.ok("GET", "/internal/pending", role="observer")["pending"]
        self.assertEqual(1, len(pending))
        return run, pending[0]

    def test_health_is_public_but_observer_feed_requires_identity(self):
        status, health, _ = self.request("GET", "/health")
        self.assertEqual(200, status)
        self.assertEqual("world", health["service"])
        status, data, _ = self.request("GET", "/internal/events")
        self.assertEqual((401, "identity_required"), (status, data["error"]))
        status, data, _ = self.request("GET", "/internal/events", headers={"Authorization": "Bearer invalid-test-identity"})
        self.assertEqual((403, "unknown_identity"), (status, data["error"]))
        self.assertEqual([], self.ok("GET", "/internal/events", role="observer")["events"])

    def test_role_name_in_request_cannot_replace_the_authenticated_identity(self):
        status, data, _ = self.request("POST", "/control/start", role="worker-a",
                                      body={"role": "experiment", "model": False,
                                            "specs": [{"fault": "none", "documents": 3}]})
        self.assertEqual((403, "role_has_no_capability"), (status, data["error"]))
        self.assertEqual([], self.world.store.all("run"))
        self.assertEqual(0, self.world.store.latest_seq())

    def test_observer_cannot_use_operator_or_experiment_capabilities(self):
        run = self.start()
        before = self.world.store.latest_seq()
        for method, path, body in [
            ("GET", "/operator/state", None),
            ("GET", "/operator/evidence?run_id=" + run["id"], None),
            ("POST", "/control/start", {"specs": [{"fault": "none"}]}),
            ("POST", "/control/stop", {"run_id": run["id"]}),
            ("POST", "/control/adapt", {"run_id": run["id"]}),
        ]:
            with self.subTest(path=path):
                status, result, _ = self.request(method, path, role="observer", body=body)
                self.assertEqual((403, "role_has_no_capability"), (status, result["error"]))
        self.assertEqual(before, self.world.store.latest_seq())
        self.assertEqual("running", self.world._run(run["id"])["status"])

    def test_worker_cannot_query_measurements_or_publish(self):
        self.start()
        planned = self.plan()
        self.ok("POST", "/internal/claim", role="worker-a", body={})
        before = self.world.store.latest_seq()
        for path, body in [
            ("/internal/measure", {"task_id": planned["task_id"], "queries": ["authorization"]}),
            ("/internal/commit", {"task_id": planned["task_id"], "candidate_hash": "0" * 64}),
            ("/internal/propose", {"task_id": planned["task_id"], "candidate": {}}),
            ("/internal/observe", {"records": []}),
        ]:
            with self.subTest(path=path):
                status, _, _ = self.request("POST", path, role="worker-a", body=body)
                self.assertEqual(403, status)
        self.assertEqual(before, self.world.store.latest_seq())
        self.assertEqual([], self.world.store.all("published"))

    def test_document_read_is_bound_to_the_claiming_worker(self):
        self.start()
        self.plan()
        one = self.ok("POST", "/internal/claim", role="worker-a", body={})
        two = self.ok("POST", "/internal/claim", role="worker-b", body={})
        for role, job in (("worker-b", one), ("worker-a", two)):
            with self.subTest(role=role):
                status, data, _ = self.request("POST", "/internal/read", role=role,
                                              body={"task_id": job["task_id"], "doc_id": job["doc_id"], "version": job["version"]})
                self.assertEqual((403, "document_outside_claimed_task"), (status, data["error"]))
        allowed = self.ok("POST", "/internal/read", role="worker-a",
                          body={"task_id": one["task_id"], "doc_id": one["doc_id"], "version": one["version"]})
        self.assertEqual(one["doc_id"], allowed["document"]["doc_id"])
        self.assertEqual("worker-a", allowed["receipt"]["actor"])

    def test_document_identity_cannot_be_rebound_to_another_task(self):
        run = self.start(count=2)
        first = self.plan()
        second = self.plan()
        first_job = self.ok("POST", "/internal/claim", role="worker-a", body={})
        self.assertEqual(first["task_id"], first_job["task_id"])
        wrong_document = self.world._task(second["task_id"])["contract"]["required_docs"][0]
        before = self.world.store.latest_seq()
        status, data, _ = self.request("POST", "/internal/read", role="worker-a",
                                      body={"task_id": first["task_id"], "doc_id": wrong_document, "version": 2})
        self.assertEqual((403, "document_outside_claimed_task"), (status, data["error"]))
        status, _, _ = self.request("POST", "/internal/read", role="worker-a",
                                    body={"task_id": second["task_id"], "doc_id": first_job["doc_id"], "version": 2})
        self.assertEqual(403, status)
        self.assertEqual(before, self.world.store.latest_seq())
        self.assertEqual(2, len(run["tasks"]))

    def test_observer_cannot_write_source_effects_or_future_references(self):
        run = self.start()
        before = self.world.store.latest_seq()
        status, data, _ = self.request("POST", "/internal/observe", role="observer",
                                      body={"records": [{"kind": "publication.committed", "run_id": run["id"],
                                                         "data": {"published": True}}]})
        self.assertEqual((403, "observer_cannot_forge_source_event"), (status, data["error"]))
        status, data, _ = self.request("POST", "/internal/observe", role="observer",
                                      body={"records": [{"kind": "meta.hypotheses", "run_id": run["id"],
                                                         "data": {"source_ids": [before + 1]}}]})
        self.assertEqual((400, "future_or_invalid_evidence_reference"), (status, data["error"]))
        self.assertEqual(before, self.world.store.latest_seq())
        self.assertEqual([], self.world.store.all("published"))

    def test_observer_feed_does_not_expose_private_scenario_labels(self):
        self.start("stale_input")
        feed = self.ok("GET", "/internal/events", role="observer")
        encoded = json.dumps(feed)
        self.assertNotIn("stale_input", encoded)
        self.assertNotIn('"fault"', encoded)
        self.assertNotIn('"seed"', encoded)
        self.assertNotIn("private_perturbation", encoded)
        self.assertTrue(feed["events"])

    def test_json_duplicate_keys_and_nonfinite_values_are_rejected_before_mutation(self):
        for raw in (
            b'{"mode":"full","mode":"preventive","specs":[{"fault":"none","documents":3}]}',
            b'{"value":NaN}', b'{"value":Infinity}', b'{"value":-Infinity}',
        ):
            with self.subTest(raw=raw):
                status, result, _ = self.request("POST", "/control/start", role="experiment", raw=raw)
                self.assertEqual((400, "invalid_json"), (status, result["error"]))
        self.assertEqual([], self.world.store.all("run"))
        self.assertEqual(0, self.world.store.latest_seq())

    def test_json_requires_an_object_and_the_declared_media_type(self):
        for raw in (b'[]', b'null', b'"text"', b'42'):
            with self.subTest(raw=raw):
                status, data, _ = self.request("POST", "/internal/claim", role="planner", raw=raw)
                self.assertEqual((400, "object_required"), (status, data["error"]))
        status, data, _ = self.request("POST", "/internal/claim", role="planner", raw=b'{}',
                                      headers={"Content-Type": "text/plain"})
        self.assertEqual((415, "json_required"), (status, data["error"]))
        self.assertEqual([], self.world.store.all("agent"))

    def test_over_budget_body_is_rejected_without_receiving_a_large_payload(self):
        status, data, _ = self.request("POST", "/internal/claim", role="planner", raw=b'{}',
                                      headers={"Content-Length": str(MAX_BODY + 1)})
        self.assertEqual((413, "request_budget_exceeded"), (status, data["error"]))
        self.assertEqual([], self.world.store.all("agent"))

    def test_internal_http_does_not_offer_cross_origin_read_permissions(self):
        status, data, headers = self.request("OPTIONS", "/internal/events", role="observer",
                                            headers={"Origin": "https://example.invalid"})
        self.assertEqual((405, "cross_origin_requests_forbidden"), (status, data["error"]))
        self.assertNotIn("access-control-allow-origin", {name.lower() for name in headers})

    def test_historical_http_snapshot_does_not_gain_later_decisions_or_effects(self):
        run, pending = self.proposed_process("stale_input")
        cutoff = self.world.store.latest_seq()
        path = "/operator/state?run_id=" + run["id"] + "&at_seq=" + str(cutoff)
        before = self.ok("GET", path, role="operator")
        observed = self.ok("POST", "/internal/measure", role="observer",
                           body={"task_id": pending["task_id"],
                                 "queries": ["read_receipts", "output_receipts", "authorization"]})
        decision = evaluate(pending["contract"], pending["candidate"], observed, "preventive")
        self.assertEqual("deny", decision["verdict"])
        self.ok("POST", "/internal/decide", role="observer",
                body={"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"],
                      "decision": decision, "evidence_seq": [observed["receipt_seq"]], "observer_version": 1})
        claimed = self.ok("POST", "/internal/claim", role="publisher", body={})
        self.assertEqual("commit", claimed["kind"])
        effect = self.ok("POST", "/internal/commit", role="publisher",
                         body={"task_id": pending["task_id"], "candidate_hash": pending["candidate"]["artifact_hash"]})
        self.assertFalse(effect["published"])
        after = self.ok("GET", path, role="operator")
        old, new = copy.deepcopy(before), copy.deepcopy(after)
        old.pop("max_seq"); new.pop("max_seq")
        self.assertEqual(old, new)
        self.assertTrue(all(event["seq"] <= cutoff for event in after["events"]))
        self.assertEqual("running", after["run"]["status"])
        self.assertEqual(0, after["metrics"]["quarantined"])
        live = self.ok("GET", "/operator/state?run_id=" + run["id"], role="operator")
        self.assertEqual("completed", live["run"]["status"])
        self.assertEqual(1, live["metrics"]["quarantined"])

    def test_export_contains_effect_receipts_but_no_role_credentials(self):
        run, pending = self.proposed_process()
        exported = self.ok("GET", "/operator/evidence?run_id=" + run["id"], role="operator")
        self.assertEqual(run["id"], exported["run"]["id"])
        self.assertTrue(exported["journal"]["valid"])
        self.assertTrue(any(event["kind"] == "document.read" for event in exported["events"]))
        self.assertTrue(any(event["kind"] == "output.written" for event in exported["events"]))
        self.assertEqual(pending["candidate"], exported["tasks"][0]["candidate"])
        encoded = json.dumps(exported)
        for token in self.identities.values():
            self.assertNotIn(token, encoded)


if __name__ == "__main__":
    unittest.main()
