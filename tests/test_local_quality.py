"""Verify the archive parser using generated test data only."""
import gzip
import hashlib
from itertools import product
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from scripts import verify_evidence as verifier


from scripts.blind_protocol_fixture import generate_campaign


def synthetic_card():
    # Parser fixtures only. These placeholders never leave the temporary test directory.
    cases = []
    controls = {"none", "rare_benign", "drift"}
    for size, family, seed in product((2, 12), verifier.FAMILIES, (31, 1729)):
        label = [size, family, seed]
        length = 22 + 2 * size + {"missing_part": -2, "revoked_authority": 1}.get(family, 0)
        cases.append(dict(documents=size, fault=family, seed=seed, prefixes=length,
                          published=family in controls, verdict="allow" if family in controls else "deny",
                          baseline_head=verifier.digest(["fixture-A", label]),
                          candidate_head=verifier.digest(["fixture-B", label]),
                          paired_decisions_sha256=verifier.digest(["fixture-trace", label])))
    pins = verifier.jsonload((verifier.ROOT / "scripts/quality/sources.json").read_bytes())
    sources = {name: hashlib.sha256((verifier.ROOT / name).read_bytes()).hexdigest()
               for name in verifier.LOCAL_SOURCES}
    sources.update({name: pins["aioc/" + name] for name in verifier.AIOC_SOURCES})
    manifest = {"cases": cases, "source_sha256": sources}
    n = len(cases)
    prefixes = sum(case["prefixes"] for case in cases)
    return dict(schema="arena-correctness-v1", trial="V3.2-smoke", status="PASS",
                date="2000-01-01", scope="synthetic SQLite document regression", sizes=[2, 12],
                families=list(verifier.FAMILIES), seeds=[31, 1729], manifest=manifest,
                manifest_sha256=verifier.digest(manifest),
                checks=dict(paired_cases=n, allow_pairs=n//3, deny_pairs=2*n//3, paired_prefixes=prefixes,
                            exact_compact_replays=prefixes, paired_measurements=n*11, compact_full_frames=n*3,
                            compact_references=n*8, material_readbacks=n*2, full_journal_checks=n*2))


class LocalQualityTests(unittest.TestCase):
    def setUp(self):
        self.card = synthetic_card()

    def assert_rejected(self, card, reason):
        # A newly computed digest alone must not make a changed result valid.
        card["manifest_sha256"] = verifier.digest(card["manifest"])
        with self.assertRaisesRegex(ValueError, reason):
            verifier.check_quality(card)

    def test_local_archive_includes_full_quality_check(self):
        with tempfile.TemporaryDirectory() as path:
            manifest = {"revision": 4, "files": {}}
            for name, blob in ((verifier.QUALITY_FILE, verifier.canonical(self.card)),
                               (verifier.CAMPAIGN_FILE, gzip.compress(verifier.canonical(generate_campaign())))):
                (Path(path) / name).write_bytes(blob)
                manifest["files"][name] = {"bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            (Path(path) / "MANIFEST.json").write_bytes(verifier.canonical(manifest))
            report = verifier.verify(path)
        quality = report["quality"]
        self.assertEqual("PASS", report["status"])
        self.assertEqual(36, quality["paired_cases"])
        self.assertEqual(12, quality["allow_pairs"])
        self.assertEqual(24, quality["deny_pairs"])
        self.assertEqual(1292, quality["paired_prefixes"])
        self.assertEqual(15, quality["source_hashes_checked"])
        self.assertEqual(10, quality["local_sources"])
        self.assertEqual(5, quality["aioc_source_pins"])

    def test_local_manifest_cannot_drop_required_entries_or_revert_revision(self):
        with tempfile.TemporaryDirectory() as path:
            for name, reason in ((verifier.QUALITY_FILE, "quality_card_missing"),
                                 (verifier.CAMPAIGN_FILE, "campaign_missing"),
                                 (None, "evidence_revision_mismatch")):
                manifest = {"revision": 4, "files": {verifier.QUALITY_FILE: {}, verifier.CAMPAIGN_FILE: {}}}
                if name:
                    del manifest["files"][name]
                else:
                    manifest["revision"] = 3
                (Path(path) / "MANIFEST.json").write_bytes(verifier.canonical(manifest))
                with self.subTest(entry=name), self.assertRaisesRegex(ValueError, reason):
                    verifier.verify(path)

    def test_invalid_status_scope_and_dimensions(self):
        for field, value in (("status", "FAIL"), ("scope", "all workloads"),
                             ("families", self.card["families"][:-1]), ("seeds", [31, 32]),
                             ("sizes", [2, 14]), ("trial", "other")):
            with self.subTest(field=field):
                self.assert_rejected({**self.card, field: value}, "quality_scope_or_status_mismatch")

    def test_stale_manifest_digest(self):
        self.card["manifest_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "quality_manifest_mismatch"):
            verifier.check_quality(self.card)

    def test_duplicate_and_missing_cases(self):
        cases = self.card["manifest"]["cases"]
        cases[-1] = cases[0]
        self.assert_rejected(self.card, "quality_duplicate_or_unexpected_case")
        cases.pop()
        self.assert_rejected(self.card, "quality_case_count_mismatch")

    def test_each_decision_and_publication_flag_is_checked(self):
        for index, case in enumerate(self.card["manifest"]["cases"]):
            for field, value in (("published", not case["published"]),
                                 ("verdict", "deny" if case["published"] else "allow")):
                with self.subTest(index=index, field=field):
                    card = deepcopy(self.card)
                    card["manifest"]["cases"][index][field] = value
                    self.assert_rejected(card, "quality_decision_mismatch")

    def test_all_counters_and_individual_prefix_lengths_are_checked(self):
        for name in self.card["checks"]:
            with self.subTest(counter=name):
                card = deepcopy(self.card)
                card["checks"][name] += 1
                self.assert_rejected(card, "quality_counters_mismatch")
        first, second = self.card["manifest"]["cases"][:2]
        first["prefixes"] += 1
        second["prefixes"] -= 1
        self.assert_rejected(self.card, "quality_prefix_count_mismatch")

    def test_reused_journal_or_malformed_decision_hash(self):
        cases = self.card["manifest"]["cases"]
        cases[-1]["candidate_head"] = cases[0]["baseline_head"]
        self.assert_rejected(self.card, "quality_invalid_or_duplicate_journal_head")
        cases[0]["paired_decisions_sha256"] = "x" * 64
        self.assert_rejected(self.card, "quality_decision_hash_invalid")

    def test_all_source_digests_are_checked_against_independent_inputs(self):
        for name in self.card["manifest"]["source_sha256"]:
            with self.subTest(source=name):
                card = deepcopy(self.card)
                card["manifest"]["source_sha256"][name] = "0" * 64
                self.assert_rejected(card, "quality_source_mismatch_")
        self.card["manifest"]["source_sha256"].popitem()
        self.assert_rejected(self.card, "quality_source_set_mismatch")
