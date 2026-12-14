"""Client orchestration regressions: process completion is not cost completion."""
from __future__ import annotations

import contextlib
import io
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import campaign, live_load


class FakeOperator:
    status = "completed"
    drained = True
    occupied = False
    mutations = []

    def __init__(self, base):
        self.base = base

    def call(self, endpoint, body=None):
        if body is not None:
            self.mutations.append((endpoint, body))
        if endpoint == "/api/runs":
            return {"id": "run-own"}
        if endpoint == "/api/state":
            return {"run": {"id": "run-operator", "status": "running"} if self.occupied else None}
        if endpoint.startswith("/api/state?"):
            return {"run": {"id": "run-own", "status": self.status}}
        if endpoint.startswith("/api/evidence?"):
            return {"run": {"id": "run-own", "status": self.status}, "tasks": [], "metrics": {},
                    "events": [{"seq": 1, "kind": "result.material", "data": {}},
                               {"seq": 2, "kind": "meta.observer_audit",
                                "data": {"raw_prefix": 1 if self.drained else 0}}]}
        if endpoint.startswith("/api/truth?"):
            return {"metrics": {"cases": 1, "missing": 0}, "qualification": {}}
        raise AssertionError(endpoint)


class CampaignCompletionTests(unittest.TestCase):
    def run_load(self, *, status="completed", drained=True, occupied=False):
        client = type("Client", (FakeOperator,), {"status": status, "drained": drained,
                                                   "occupied": occupied, "mutations": []})
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "load"
            argv = ["live_load.py", "--target", "1", "--tasks", "1", "--out", str(output)]
            with patch.object(live_load, "Operator", client), patch("sys.argv", argv), \
                    patch.object(live_load.time, "monotonic", side_effect=itertools.count(0, 31)), \
                    patch.object(live_load.time, "sleep"), contextlib.redirect_stdout(io.StringIO()):
                result = live_load.main()
            report = json.loads((output / "summary.json").read_text())
        return result, report, client.mutations

    def test_numeric_target_does_not_override_stopped_process(self):
        code, report, _ = self.run_load(status="stopped")
        self.assertEqual(1, report["source_events"])
        self.assertEqual(2, code)
        self.assertEqual("STOPPED_OR_INCOMPLETE", report["status"])

    def test_numeric_target_does_not_override_missing_observer_cost(self):
        code, report, _ = self.run_load(drained=False)
        self.assertEqual(1, report["source_events"])
        self.assertEqual(2, code)
        self.assertFalse(report["batches"][0]["observer_drain"]["complete"])

    def test_complete_drained_process_reaches_target(self):
        code, report, _ = self.run_load()
        self.assertEqual(0, code)
        self.assertEqual("TARGET_REACHED", report["status"])

    def test_existing_operator_run_is_neither_started_over_nor_stopped(self):
        code, report, mutations = self.run_load(occupied=True)
        self.assertEqual(2, code)
        self.assertEqual("PENDING_OPERATOR_RUN", report["status"])
        self.assertEqual([], mutations)

    def test_campaign_preserves_completed_process_with_incomplete_measurement(self):
        client = type("Client", (FakeOperator,), {"drained": False, "mutations": []})
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(campaign, "Operator", client), \
                    patch.object(campaign.time, "monotonic", side_effect=itertools.count(0, 31)), \
                    patch.object(campaign.time, "sleep"), contextlib.redirect_stdout(io.StringIO()):
                code = campaign.main(["--modes", "preventive", "--tasks", "1", "--out", temporary])
            report = json.loads(next(Path(temporary).glob("*/summary.json")).read_text())
        self.assertEqual(2, code)
        self.assertTrue(report["processes_completed"])
        self.assertFalse(report["observation_cost_complete"])
        self.assertEqual("INCOMPLETE_OBSERVATION", report["status"])


if __name__ == "__main__":
    unittest.main()
