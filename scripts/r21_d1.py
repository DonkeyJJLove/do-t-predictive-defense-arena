#!/usr/bin/env python3
"""Reproduce R21-D1: 400-session synthetic development run through real OTel.

This is deliberately NOT the R21 final holdout and cannot qualify a system
advantage. It tests the OTLP data path and compares reinvestment with an
equally informed Bayes recipient under the preregistered D0 signal model.
Only the observation records enter OTel; labels remain in evaluator memory.
"""
from __future__ import annotations

import hashlib
import json
import math
import pathlib
import random
import re
import socket
import subprocess
import tarfile
import tempfile
import time
import urllib.request

SEED = 20261218
SESSION_COUNT = 400
QUALITY_A = 0.75
QUALITY_B = 0.90
DECISION_THRESHOLD = 0.90
OTEL_VERSION = "0.167.0"
OTEL_ARCHIVE_URL = (
    "https://github.com/open-telemetry/opentelemetry-collector-releases/releases/"
    "download/v0.167.0/otelcol-contrib_0.167.0_windows_amd64.tar.gz"
)
OTEL_ARCHIVE_SHA256 = "ef35fd842f49c3627c3b252a4ff59842114753160fd97fdac877b3dc218dd51a"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def generate_sessions(seed: int = SEED, count: int = SESSION_COUNT) -> list[dict[str, int | str]]:
    """Independent Bernoulli sessions; truth is not part of any observation."""
    rng = random.Random(seed)
    sessions = []
    for index in range(count):
        truth = rng.randrange(2)
        signal_a = truth if rng.random() < QUALITY_A else 1 - truth
        signal_b = truth if rng.random() < QUALITY_B else 1 - truth
        sessions.append({"session_id": f"session-{index:04d}", "truth": truth,
                         "A": signal_a, "B": signal_b})
    return sessions


def decide(signals: list[tuple[float, int]], threshold: float = DECISION_THRESHOLD) -> int | None:
    """Bayes posterior under the declared independent symmetric channels."""
    log_odds = sum(math.log(q / (1 - q)) * (1 if signal == 1 else -1)
                   for q, signal in signals)
    posterior = 1 / (1 + math.exp(-log_odds))
    if posterior >= threshold:
        return 1
    if posterior <= 1 - threshold:
        return 0
    return None


def arm_metrics(sessions: list[dict], observations: dict[str, dict[str, int]], arm: str) -> dict:
    tp = fp = tn = fn = abstain = 0
    for session in sessions:
        sid, truth = session["session_id"], session["truth"]
        found = observations[sid]
        signals = [(QUALITY_A, found["A"])]
        if arm != "no_reinvestment":
            signals.append((QUALITY_B, found["B"]))
        decision = decide(signals)
        if decision is None:
            abstain += 1
        elif truth == 1 and decision == 1:
            tp += 1
        elif truth == 0 and decision == 1:
            fp += 1
        elif truth == 0 and decision == 0:
            tn += 1
        else:
            fn += 1
    total = len(sessions)
    negatives = sum(s["truth"] == 0 for s in sessions)
    positives = total - negatives
    correct = tp + tn
    return {
        "sessions": total, "correct_resolutions": correct,
        "wrong_resolutions": fp + fn, "abstentions": abstain,
        "share_correct_all_sessions": correct / total if total else None,
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "fpr_all_negative_sessions": fp / negatives if negatives else None,
        "fnr_all_positive_sessions": fn / positives if positives else None,
        "independent_class_counts": {"negative": negatives, "positive": positives},
    }


def fetch_collector(root: pathlib.Path) -> pathlib.Path:
    archive = root / "otelcol-contrib.tar.gz"
    digest = hashlib.sha256()
    request = urllib.request.Request(OTEL_ARCHIVE_URL, headers={"User-Agent": "R21-D1-development"})
    with urllib.request.urlopen(request, timeout=90) as response, archive.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            output.write(chunk)
    if digest.hexdigest() != OTEL_ARCHIVE_SHA256:
        raise RuntimeError("Official Collector archive SHA-256 mismatch")
    with tarfile.open(archive, "r:gz") as bundle:
        matches = [member for member in bundle.getmembers()
                   if pathlib.PurePosixPath(member.name).name.lower() == "otelcol-contrib.exe" and member.isfile()]
        if len(matches) != 1:
            raise RuntimeError("Expected exactly one otelcol-contrib.exe")
        member = matches[0]
        member_path = pathlib.PurePosixPath(member.name)
        if member_path.is_absolute() or ".." in member_path.parts:
            raise RuntimeError("Unsafe path in official Collector archive")
        executable = root / "otelcol-contrib.exe"
        with bundle.extractfile(member) as source, executable.open("wb") as target:
            if source is None:
                raise RuntimeError("Collector executable could not be read")
            while chunk := source.read(1024 * 1024):
                target.write(chunk)
    return executable


def otlp_payload(sessions: list[dict]) -> dict:
    records = []
    for index, session in enumerate(sessions):
        for offset, (source, _) in enumerate((("A", QUALITY_A), ("B", QUALITY_B))):
            records.append({
                "timeUnixNano": str(1_766_000_000_000_000_000 + index * 2 + offset),
                "body": {"stringValue": "independent synthetic evidence"},
                "attributes": [
                    {"key": "session_id", "value": {"stringValue": session["session_id"]}},
                    {"key": "source", "value": {"stringValue": source}},
                    {"key": "signal", "value": {"intValue": session[source]}},
                ],
            })
    return {"resourceLogs": [{"resource": {"attributes": []},
             "scopeLogs": [{"scope": {"name": "r21-d1", "version": "1"}, "logRecords": records}]}]}


def parse_debug_export(text: str) -> list[dict]:
    records = []
    current: dict = {}
    for line in text.splitlines():
        if re.search(r"LogRecord\s+#\d+", line):
            current = {}
        match = re.search(r"-> session_id: Str\((session-\d{4})\)", line)
        if match:
            current["session_id"] = match.group(1)
        match = re.search(r"-> source: Str\(([AB])\)", line)
        if match:
            current["source"] = match.group(1)
        match = re.search(r"-> signal: (?:Int|Int64|Uint|Uint64)\((-?\d+)\)", line)
        if match:
            current["signal"] = int(match.group(1))
        if set(current) == {"session_id", "source", "signal"}:
            records.append(current)
            current = {}
    return records


def run_collector(executable: pathlib.Path, root: pathlib.Path, payload: dict) -> tuple[list[dict], int, str]:
    config = root / "collector.yaml"
    export_log = root / "collector.log"
    config.write_text(
        "receivers:\n  otlp:\n    protocols:\n      http:\n        endpoint: 127.0.0.1:4318\n"
        "processors:\n  batch:\n    timeout: 200ms\n"
        "exporters:\n  debug:\n    verbosity: detailed\n"
        "service:\n  pipelines:\n    logs:\n      receivers: [otlp]\n      processors: [batch]\n      exporters: [debug]\n",
        encoding="utf-8",
    )
    with export_log.open("w", encoding="utf-8") as log_file:
        process = subprocess.Popen([str(executable), "--config", str(config)],
                                   stdout=log_file, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Collector exited before OTLP batch was sent")
                try:
                    with socket.create_connection(("127.0.0.1", 4318), timeout=0.3):
                        break
                except OSError:
                    time.sleep(0.2)
            else:
                raise TimeoutError("Collector startup timed out")
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            request = urllib.request.Request("http://127.0.0.1:4318/v1/logs", data=body,
                headers={"Content-Type": "application/json", "User-Agent": "R21-D1-development"}, method="POST")
            with urllib.request.urlopen(request, timeout=30) as response:
                status = response.status
                response.read(256)
            time.sleep(3)
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    output = export_log.read_text(encoding="utf-8", errors="replace")
    return parse_debug_export(output), status, output


def main() -> int:
    source = pathlib.Path(__file__).read_bytes()
    sessions = generate_sessions()
    plan = {"schema": "R21-D1-development-v1", "seed": SEED, "session_count": SESSION_COUNT,
            "channel_accuracy": {"A": QUALITY_A, "B": QUALITY_B}, "threshold": DECISION_THRESHOLD,
            "otel_version": OTEL_VERSION, "otel_archive_sha256": OTEL_ARCHIVE_SHA256,
            "label_transport": "truth excluded from OTLP; evaluator-only",
            "script_sha256": sha256(source), "status": "DEVELOPMENT_ONLY"}
    plan_hash = sha256(canonical(plan))
    with tempfile.TemporaryDirectory(prefix="r21-d1-") as temporary:
        root = pathlib.Path(temporary)
        collector = fetch_collector(root)
        records, http_status, exported = run_collector(collector, root, otlp_payload(sessions))
    if http_status not in (200, 202) or len(records) != SESSION_COUNT * 2:
        print(json.dumps({"status": "INCOMPLETE", "otlp_http_status": http_status,
                          "expected_records": SESSION_COUNT * 2, "exported_records": len(records)}))
        return 2
    observations = {session["session_id"]: {"A": None, "B": None} for session in sessions}
    for record in records:
        if record["session_id"] in observations:
            observations[record["session_id"]][record["source"]] = record["signal"]
    if any(v["A"] is None or v["B"] is None for v in observations.values()):
        print(json.dumps({"status": "INCOMPLETE", "reason": "collector_export_did_not_round_trip_all_signals"}))
        return 2
    arms = {name: arm_metrics(sessions, observations, name)
            for name in ("grouped_planner", "no_reinvestment", "r21_reinvestment", "otel_full_path")}
    payload = {
        "status": "DEVELOPMENT_COMPLETE_NOT_R21_HOLDOUT", "study_id": "R21-D1",
        "seed": SEED, "independent_synthetic_sessions": SESSION_COUNT,
        "script_sha256": plan["script_sha256"], "pre_run_plan": plan,
        "pre_run_plan_sha256": plan_hash,
        "dataset_sha256": sha256(canonical(sessions)),
        "collector_export_sha256": sha256(exported.encode("utf-8")),
        "otel": {"distribution": "otelcol-contrib", "version": OTEL_VERSION,
                 "archive_sha256": OTEL_ARCHIVE_SHA256, "otlp_http_status": http_status,
                 "records_received_and_reexported": len(records)},
        "arms": arms,
        "paired_difference_pp_vs_otel": {
            name: round(100 * (arms[name]["share_correct_all_sessions"] - arms["otel_full_path"]["share_correct_all_sessions"]), 3)
            for name in ("grouped_planner", "no_reinvestment", "r21_reinvestment")},
        "full_cost_budget": {"status": "NOT_MEASURED",
            "note": "This development run checks the OTel data path and decisions, not equal whole-system cost."},
        "final_holdout": "NOT_OPENED",
        "limitations": ["synthetic channels with known reliabilities", "Bayes recipient and R21 have the same two independent observations",
                        "no population FPR/FNR qualification", "not evidence of Windows threat detection"],
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
