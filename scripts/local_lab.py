"""Development-only subprocess harness. Docker is the isolation boundary."""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=28990)
    args = parser.parse_args()
    subprocess.run([sys.executable, str(ROOT / "scripts/configure.py"), "--port", str(args.port)], check=True)
    identities = json.loads((ROOT / "runtime/identities.json").read_text())
    local_env = {}
    for row in (ROOT / ".env").read_text().splitlines():
        if "=" in row: k,v = row.split("=",1); local_env[k] = v
    port = args.port
    runtime = ROOT / "runtime/local"; runtime.mkdir(parents=True, exist_ok=True)
    common = {**os.environ, "PYTHONUNBUFFERED": "1", "ARENA_BIND": "127.0.0.1", "ARENA_IDENTITIES": str(ROOT / "runtime/identities.json"), "WORLD_URL": f"http://127.0.0.1:{port+1}", "EXPERIMENT_URL": f"http://127.0.0.1:{port+4}", "MODEL_URL": f"http://127.0.0.1:{port+5}", "MODEL_TOKEN": local_env["MODEL_TOKEN"], "EXPERIMENT_TOKEN": local_env["EXPERIMENT_CONTROL_TOKEN"], "WEB_DIR": str(ROOT / "web"), "PUBLIC_PORT": str(port)}
    services = [("world", port+1, {"ARENA_DB": str(runtime / "world.sqlite")}),
                ("model_gateway", port+5, {"BIELIK_URL": local_env["BIELIK_URL"], "GPT_OSS_URL": local_env["GPT_OSS_URL"]}),
                ("proxy", port+2, {"ARENA_TOKEN": identities["proxy"], "BACKENDS": f"http://127.0.0.1:{port+1},http://127.0.0.1:{port+1}"}),
                ("experiment", port+4, {"ARENA_TOKEN": identities["experiment"], "TRUTH_DB": str(runtime / "truth.sqlite")}),
                ("gateway", port, {"ARENA_TOKEN": identities["operator"]}),
                ("guardian", port+3, {"ARENA_TOKEN": identities["observer"], "OBSERVER_DATA": str(runtime / "observer")})]
    for role in ("planner", "worker-a", "worker-b", "analyst", "verifier", "aggregator", "publisher"):
        services.append(("agents", 0, {"ARENA_ROLE": role, "ARENA_TOKEN": identities[role], "WORLD_URL": f"http://127.0.0.1:{port+2}"}))
    processes, logs = [], []
    try:
        for module, service_port, env in services:
            name = env.get("ARENA_ROLE", module)
            handle = (runtime / (name + ".log")).open("w")
            logs.append(handle)
            proc = subprocess.Popen([sys.executable, "-m", "arena." + module], cwd=ROOT, env={**common, "ARENA_PORT": str(service_port), **env}, stdout=handle, stderr=subprocess.STDOUT)
            processes.append(proc)
            time.sleep(.15)
        print(json.dumps({"url": f"http://127.0.0.1:{port}", "mode": "local-subprocess-development", "docker_isolation": False, "processes": [p.pid for p in processes]}), flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(1)
        raise RuntimeError("a service exited; inspect runtime/local logs")
    finally:
        for proc in processes:
            if proc.poll() is None: proc.terminate()
        for proc in processes:
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill()
        for handle in logs: handle.close()


if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: pass
