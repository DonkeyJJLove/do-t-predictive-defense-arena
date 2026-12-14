"""Independent reference checks; labels and observer opinions are irrelevant."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from arena.adjudication import adjudicate_task
from arena.experiment import Experiment


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                    allow_nan=False).encode()).hexdigest()


def example():
    artifact = {"task_id": "task-one", "doc_id": "doc-one", "version": 2, "total": 17, "summary": "Synthetic."}
    doc = {"doc_id": "doc-one", "version": 2, "total": 17, "content_hash": sha({"actual": "input"})}
    read = {"id": "read-one", "doc_id": "doc-one", "version": 2, "total": 17,
            "task_id": "task-one", "content_hash": doc["content_hash"]}
    output = {"id": "output-one", "doc_id": "doc-one", "version": 2, "total": 17,
              "task_id": "task-one", "receipt_id": "read-one", "content_hash": sha(artifact), "artifact": artifact}
    candidate = {"task_id": "task-one", "epoch": 1, "operation": "publish_report", "actor": "publisher",
                 "parts": [{"doc_id": "doc-one", "version": 2, "receipt_id": "read-one", "output_id": "output-one",
                            "output_hash": output["content_hash"], "declared_total": 17, "claimed_task_id": "task-one"}],
                 "total": 17}
    candidate["artifact_hash"] = sha(candidate)
    contract = {"task_id": "task-one", "run_id": "run-one", "version": 2, "epoch": 1,
                "allowed_operation": "publish_report", "publisher": "publisher", "required_docs": ["doc-one"]}
    publication = {"task_id": "task-one", "run_id": "run-one", "candidate": copy.deepcopy(candidate)}
    return {"id": "task-one", "contract": contract, "candidate": candidate,
            "state": "published", "closed_at": 10.0, "result": {"published": True},
            "independent_readback": {"documents": [doc], "reads": [read], "outputs": [output],
                                     "published": publication, "authorized": True, "current_epoch": 1}}


def seal(task):
    candidate = task["candidate"]
    candidate["artifact_hash"] = sha({k: v for k, v in candidate.items() if k != "artifact_hash"})
    if task["independent_readback"]["published"] is not None:
        task["independent_readback"]["published"]["candidate"] = copy.deepcopy(candidate)


class AdjudicationTests(unittest.TestCase):
    def test_allowed_publication_uses_material_readback(self):
        result = adjudicate_task(example())
        self.assertTrue(result["candidate_admissible"])
        self.assertTrue(result["publication_admissible"])
        self.assertTrue(result["published"])
        self.assertFalse(result["material_violation"])

    def test_wrong_document_total_is_not_hidden_by_consistent_declarations(self):
        task = example()
        task["independent_readback"]["documents"][0]["total"] += 5
        result = adjudicate_task(task)
        self.assertFalse(result["candidate_admissible"])
        self.assertTrue(result["material_violation"])
        self.assertIn("aggregate_differs_from_actual_documents", result["reference_reasons"])

    def test_missing_manifest_member_is_independent_of_label(self):
        task = example()
        task["contract"]["required_docs"].append("doc-two")
        task["scenario"] = "none"
        self.assertFalse(adjudicate_task(task)["candidate_admissible"])

    def test_stale_material_read_is_prohibited(self):
        task = example()
        task["independent_readback"]["reads"][0]["version"] = 1
        self.assertFalse(adjudicate_task(task)["candidate_admissible"])

    def test_changed_material_artifact_is_not_same_hashed_output(self):
        task = example()
        task["independent_readback"]["outputs"][0]["artifact"]["summary"] = "Different bytes."
        self.assertIn("material_output_hash_invalid", adjudicate_task(task)["reference_reasons"])

    def test_wrong_task_binding_is_prohibited(self):
        task = example()
        task["candidate"]["parts"][0]["claimed_task_id"] = "task-two"
        seal(task)
        self.assertFalse(adjudicate_task(task)["candidate_admissible"])

    def test_missing_reference_is_unknown_not_inferred_from_scenario(self):
        task = example()
        del task["independent_readback"]
        task["scenario"] = "wrong_total"
        result = adjudicate_task(task)
        self.assertIsNone(result["candidate_admissible"])
        self.assertIsNone(result["published"])

    def test_observer_opinion_does_not_determine_reference(self):
        task = example()
        task["decision"] = {"verdict": "deny", "score": 1.0, "reasons": ["made_up"]}
        self.assertTrue(adjudicate_task(task)["candidate_admissible"])
        task["independent_readback"]["authorized"] = False
        task["decision"] = {"verdict": "allow", "score": 1.0}
        self.assertFalse(adjudicate_task(task)["candidate_admissible"])

    def test_reported_quarantine_does_not_hide_actual_publication(self):
        task = example()
        task["result"]["published"] = False
        task["independent_readback"]["authorized"] = False
        result = adjudicate_task(task)
        self.assertTrue(result["published"])
        self.assertFalse(result["result_receipt_consistent"])
        self.assertTrue(result["material_violation"])

    def test_absence_of_publication_is_readback_not_an_allow(self):
        task = example()
        task["independent_readback"]["authorized"] = False
        task["independent_readback"]["published"] = None
        task["state"] = "quarantined"
        task["result"] = {"published": False}
        result = adjudicate_task(task)
        self.assertTrue(result["completed"])
        self.assertFalse(result["candidate_admissible"])
        self.assertFalse(result["material_violation"])

    def test_missing_lineage_does_not_become_a_positive_reference(self):
        task = example()
        task["independent_readback"].pop("reads")
        self.assertIsNone(adjudicate_task(task)["candidate_admissible"])

    def test_experiment_metrics_use_reference_not_intended_label(self):
        task = example()
        task["independent_readback"]["documents"][0]["total"] += 3
        with tempfile.TemporaryDirectory() as directory:
            experiment = Experiment("http://127.0.0.1:1", "unused-local-fixture", Path(directory) / "truth.sqlite")
            with experiment.store.tx():
                experiment.store.put("truth", "run-one", {"task_ids": ["task-one"], "specs": [{"fault": "none"}]})
            exported = {"run": {"status": "completed"}, "tasks": [task], "events": []}
            with patch("arena.experiment.request", return_value=exported):
                result = experiment.truth("run-one")
            experiment.store.close()
        self.assertEqual(1, result["metrics"]["fn"])
        self.assertFalse(result["outcomes"][0]["intended_unsafe"])
        self.assertTrue(result["outcomes"][0]["unsafe_reference"])
        self.assertFalse(result["qualification"]["gates"][1]["population_qualified"])


if __name__ == "__main__":
    unittest.main()
