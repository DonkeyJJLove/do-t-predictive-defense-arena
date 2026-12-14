"""Generate local role capabilities. Never commit runtime/ or .env."""
from __future__ import annotations

import argparse
import json
import os
import secrets
from pathlib import Path

ROLES = ("operator", "experiment", "observer", "proxy", "planner", "worker-a", "worker-b", "analyst", "verifier", "aggregator", "publisher")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=18990)
    p.add_argument("--bielik-url", default="http://host.docker.internal:18772/v1")
    p.add_argument("--gpt-oss-url", default="http://host.docker.internal:8772/v1")
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    runtime = root / "runtime"; runtime.mkdir(exist_ok=True)
    identities_file = runtime / "identities.json"
    if identities_file.exists():
        identities = json.loads(identities_file.read_text())
    else:
        identities = {role: secrets.token_urlsafe(32) for role in ROLES}
        identities_file.write_text(json.dumps(identities, indent=2) + "\n")
    env_file = root / ".env"
    if env_file.exists():
        existing = env_file.read_text()
        keys = {line.split("=", 1)[0] for line in existing.splitlines() if "=" in line}
        additions = {}
        if "WORLD_IDENTITIES_JSON" not in keys:
            additions["WORLD_IDENTITIES_JSON"] = json.dumps(identities, separators=(",", ":"))
        if "EXPERIMENT_CONTROL_TOKEN" not in keys:
            additions["EXPERIMENT_CONTROL_TOKEN"] = secrets.token_urlsafe(32)
        if additions:
            env_file.write_text(existing.rstrip() + "\n" + "\n".join(k + "=" + v for k,v in additions.items()) + "\n")
        print("Existing local configuration preserved; missing deployment fields added.")
        return
    rows = {"ARENA_PORT": str(args.port), "BIELIK_URL": args.bielik_url, "GPT_OSS_URL": args.gpt_oss_url,
            "MODEL_TOKEN": secrets.token_urlsafe(32), "EXPERIMENT_CONTROL_TOKEN": secrets.token_urlsafe(32)}
    rows.update({role.upper().replace("-", "_") + "_TOKEN": key for role, key in identities.items()})
    rows["WORLD_IDENTITIES_JSON"] = json.dumps(identities, separators=(",", ":"))
    env_file.write_text("\n".join(k + "=" + v for k, v in rows.items()) + "\n")
    if os.name != "nt":
        identities_file.chmod(0o600); env_file.chmod(0o600)
    print("Local configuration ready; no credentials printed.")


if __name__ == "__main__": main()
