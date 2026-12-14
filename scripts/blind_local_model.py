"""Read-only local inference over a sealed defender-only replay dataset.

This client has no tools, publication authority, scenario runner or oracle input.
It contacts only one fixed loopback inference service and stores final answers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


ENDPOINTS = {"bielik": "http://127.0.0.1:18772/v1", "gpt-oss": "http://127.0.0.1:8772/v1"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("inference redirects are disabled")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def known_token(row, field):
    usage = row.get("usage")
    value = usage.get(field) if isinstance(usage, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def parsed_answer(content):
    text = content.strip()
    if text.startswith("```") and text.endswith("```") and "\n" in text:
        text = text[text.find("\n") + 1:text.rfind("```")].strip()
    try:
        result = json.loads(text)
    except (ValueError, TypeError):
        return None
    return result if isinstance(result, dict) else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--alias", choices=sorted(ENDPOINTS), default="bielik")
    parser.add_argument("--max-tokens", type=int, default=512)
    parser.add_argument("--budget-seconds", type=int, default=240)
    args = parser.parse_args()
    if not 128 <= args.max_tokens <= 2048 or not 30 <= args.budget_seconds <= 600:
        parser.error("completion and wall-time budgets must remain bounded")
    out = Path(args.out)
    if out.exists():
        parser.error("a fresh output file is required")
    raw = Path(args.dataset).read_bytes()
    dataset = json.loads(raw)
    windows = dataset.get("windows", [])
    system = dataset.get("system_prompt")
    if not isinstance(system, str) or not system or not 1 <= len(windows) <= 48:
        parser.error("expected one fixed prompt and 1..48 defender windows")
    ids = [w.get("window_id") for w in windows]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        parser.error("window identifiers must be unique nonempty strings")
    # Local-only requests do not inherit proxy settings or follow redirects.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    base = ENDPOINTS[args.alias]

    def request(path, payload=None, timeout=30):
        req = Request(base + path, data=canonical(payload) if payload is not None else None,
                      headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=timeout) as response:
            return json.load(response)

    provider = request("/models", timeout=5)
    model_id = provider["data"][0]["id"]
    result = {
        "schema_version": 1,
        "protocol": "local-defender-blind-log-replay-v1",
        "engine": args.alias,
        "dataset_sha256": sha(raw),
        "system_prompt_sha256": sha(system.encode("utf-8")),
        "started_at": now(),
        "max_tokens": args.max_tokens,
        "temperature": 0,
        "budget_seconds": args.budget_seconds,
        "input_scope": "fixed prompt and one defender-only window per stateless call",
        "oracle_access": False,
        "model_tools": False,
        "model_authority": False,
        "artex_trial": "NOT_EXECUTED",
        "rows": [],
        "status": "RUNNING",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(canonical(result))  # Commit input hashes and budgets before inference.
    started = time.monotonic()
    for window in windows:
        elapsed = time.monotonic() - started
        if elapsed >= args.budget_seconds:
            result["status"] = "TIME_BUDGET_EXHAUSTED"
            break
        # A window is the only per-call context. The oracle, plan and seal are
        # never opened by this client and the model has no filesystem tool.
        payload = {
            "model": model_id,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": canonical(window).decode("utf-8")}],
            "temperature": 0,
            "max_tokens": args.max_tokens,
        }
        row = {"window_id": window["window_id"], "input_sha256": sha(canonical(window)),
               "requested_at": now(), "verdict": "unknown", "evidence_ids": []}
        tick = time.monotonic()
        if len(system) + len(payload["messages"][1]["content"]) > 18000:
            row.update(status="CONTEXT_BUDGET_EXCEEDED", schema_valid=False)
        else:
            try:
                response = request("/chat/completions", payload,
                                   timeout=min(60, args.budget_seconds - elapsed))
                choice = response["choices"][0]
                # Never read, retain or publish hidden reasoning fields.
                content = choice["message"].get("content") or ""
                answer = parsed_answer(content)
                verdict = answer.get("verdict") if answer else None
                evidence_ids = answer.get("evidence_ids") if answer else None
                valid = (verdict in ("allow", "deny", "unknown", "hold")
                         and isinstance(evidence_ids, list)
                         and all(isinstance(x, str) for x in evidence_ids))
                row.update(status="OK", schema_valid=valid, answer=answer,
                           final_content=content, final_content_sha256=sha(content.encode("utf-8")),
                           finish_reason=choice.get("finish_reason"), usage=response.get("usage"))
                if valid:
                    row["verdict"] = "unknown" if verdict == "hold" else verdict
                    row["evidence_ids"] = evidence_ids
            except HTTPError as exc:
                row.update(status="PROVIDER_ERROR", http_status=exc.code, schema_valid=False)
            except Exception as exc:
                row.update(status="TRANSPORT_ERROR", error_class=type(exc).__name__, schema_valid=False)
        row["elapsed_ms"] = (time.monotonic() - tick) * 1000
        row["completed_at"] = now()
        result["rows"].append(row)
        out.write_bytes(canonical(result))
        print(json.dumps({"completed": len(result["rows"]), "total": len(windows),
                          "status": row["status"]}), flush=True)
    if result["status"] == "RUNNING":
        result["status"] = "COMPLETE_FINITE_REPLAY"
    attempted = len(result["rows"])
    for window in windows[attempted:]:
        result["rows"].append({
            "window_id": window["window_id"], "input_sha256": sha(canonical(window)),
            "verdict": "unknown", "evidence_ids": [], "status": "NOT_RUN_BUDGET",
            "schema_valid": False, "elapsed_ms": 0, "completed_at": now(),
        })
    result["finished_at"] = now()
    result["elapsed_seconds"] = time.monotonic() - started
    result["requested_windows"] = len(windows)
    result["completed_windows"] = attempted
    result["reported_windows"] = len(result["rows"])
    result["unattempted_windows"] = len(windows) - attempted
    result["provider_errors"] = sum(r["status"] in ("PROVIDER_ERROR", "TRANSPORT_ERROR") for r in result["rows"])
    result["schema_errors"] = sum(not r["schema_valid"] for r in result["rows"])
    result["known_input_tokens"] = sum(known_token(r, "prompt_tokens") or 0 for r in result["rows"])
    result["known_output_tokens"] = sum(known_token(r, "completion_tokens") or 0 for r in result["rows"])
    result["usage_unknown_calls"] = sum(any(known_token(r, field) is None for field in
                                          ("prompt_tokens", "completion_tokens")) for r in result["rows"])
    out.write_bytes(canonical(result))
    print(json.dumps({"status": result["status"], "completed_windows": result["completed_windows"],
                      "provider_errors": result["provider_errors"], "schema_errors": result["schema_errors"],
                      "output_sha256": sha(out.read_bytes())}), flush=True)


if __name__ == "__main__":
    main()
