"""Run finite campaigns in fresh, separately named Docker Compose projects.

Existing images are pinned by image ID; nothing is built or pulled. Every
stream gets new role credentials, an unused loopback port and fresh named
volumes. Only projects created by this runner may be stopped. Volumes and
exported evidence are retained. The main Arena project is never addressed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.campaign import MODES, Operator, encoded, save
from scripts.configure import ROLES

ROOT = Path(__file__).resolve().parents[1]
OWNER_PROTOCOL = "arena-isolated-compose-owner-v1"
PROJECT_PATTERN = re.compile(r"arena-qual-[0-9]{8}t[0-9]{6}-[a-f0-9]{12}-s[0-9]{2}\Z")
IMAGE_PATTERN = re.compile(r"sha256:[a-f0-9]{64}\Z")
SERVICES = ("world", "world-replica", "load-balancer", "observer", "experiment", "models",
            "planner", "worker-a", "worker-b", "analyst", "verifier", "aggregator", "publisher", "gateway")
MODEL_DEFAULTS = {"BIELIK_URL": "http://host.docker.internal:18772/v1", "GPT_OSS_URL": "http://host.docker.internal:8772/v1"}


class Rejected(RuntimeError):
    """Fixed, non-secret reason suitable for a public execution receipt."""


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def project_name(index):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dt%H%M%S")
    return "arena-qual-" + stamp + "-" + secrets.token_hex(6) + "-s" + str(index).zfill(2)


def validate_project(project):
    if not PROJECT_PATTERN.fullmatch(project):
        raise Rejected("project_name_is_not_an_owned_qualification_namespace")


def model_config(path):
    """Read only the two preconfigured model destinations, never role secrets."""
    values = dict(MODEL_DEFAULTS)
    if path.exists():
        for line in path.read_text().splitlines():
            key, separator, value = line.partition("=")
            key = key.strip()
            if separator and key in values:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                values[key] = value
    for value in values.values():
        parsed = urlsplit(value)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or any(x in value for x in ("\n", "\r", "$"))):
            raise Rejected("model_configuration_must_be_a_literal_existing_destination")
    return values


def fresh_environment(models, port):
    identities = {role: secrets.token_urlsafe(32) for role in ROLES}
    values = {**models, "ARENA_PORT": str(port), "MODEL_TOKEN": secrets.token_urlsafe(32),
              "EXPERIMENT_CONTROL_TOKEN": secrets.token_urlsafe(32)}
    values.update({role.upper().replace("-", "_") + "_TOKEN": token for role, token in identities.items()})
    values["WORLD_IDENTITIES_JSON"] = json.dumps(identities, separators=(",", ":"))
    return values


def private_file(path, payload):
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(payload)


def reserve_port(requested=None):
    choices = [requested] if requested is not None else list(range(19000, 19101))
    secrets.SystemRandom().shuffle(choices)
    for port in choices:
        if type(port) is not int or not 19000 <= port <= 19100:
            raise Rejected("qualification_port_outside_19000_19100")
        held = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            held.bind(("127.0.0.1", port))
            return port, held
        except OSError:
            held.close()
    raise Rejected("no_free_qualification_loopback_port")


def validate_config(config, project, image, port):
    """Reject configurations able to name the main project's resources."""
    validate_project(project)
    if config.get("name") != project or not IMAGE_PATTERN.fullmatch(image):
        raise Rejected("compose_identity_or_image_mismatch")
    services = config.get("services", {})
    if set(services) != set(SERVICES):
        raise Rejected("unexpected_service_catalog")
    if config.get("secrets") or config.get("configs"):
        raise Rejected("external_configuration_mounts_not_allowed")
    for category in ("networks", "volumes"):
        if not config.get(category):
            raise Rejected("missing_project_resources")
        for item in config[category].values():
            if item.get("external") or not item.get("name", "").startswith(project + "_"):
                raise Rejected("resource_is_not_private_to_this_project")
    for name, service in services.items():
        if service.get("image") != image or service.get("container_name"):
            raise Rejected("service_image_or_container_namespace_mismatch")
        if (service.get("privileged") or service.get("network_mode") or service.get("pid") == "host"
                or service.get("ipc") == "host" or service.get("devices") or service.get("cap_add")
                or service.get("volumes_from") or service.get("external_links") or service.get("links")
                or service.get("uts") == "host" or service.get("userns_mode") == "host"):
            raise Rejected("host_privilege_not_allowed")
        if not service.get("read_only") or "ALL" not in service.get("cap_drop", []):
            raise Rejected("read_only_and_capability_restrictions_required")
        if any(network not in config["networks"] for network in service.get("networks", {})):
            raise Rejected("service_network_outside_private_catalog")
        for volume in service.get("volumes", []):
            if (volume.get("type") != "volume" or volume.get("source") not in config["volumes"]
                    or volume.get("target") not in ("/data", "/truth")):
                raise Rejected("bind_or_unexpected_volume_not_allowed")
        ports = service.get("ports", [])
        if name != "gateway" and ports:
            raise Rejected("non_gateway_published_port")
        if name == "gateway" and (len(ports) != 1 or ports[0].get("host_ip") != "127.0.0.1"
                or str(ports[0].get("published")) != str(port) or ports[0].get("target") != 8080):
            raise Rejected("gateway_is_not_the_reserved_loopback_port")
    return {"volumes": sorted(item["name"] for item in config["volumes"].values()),
            "networks": sorted(item["name"] for item in config["networks"].values()),
            "services": sorted(services)}


class Commands:
    def __init__(self, environment=None):
        self.environment = {key: value for key, value in (environment or os.environ).items() if not key.startswith("COMPOSE_")}
        self.receipts = []

    def run(self, args, operation, *, timeout=60, environment=None, allow_failure=False):
        started = time.monotonic()
        try:
            result = subprocess.run(args, cwd=ROOT, env=environment or self.environment,
                                    capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            self.receipts.append({"operation": operation, "status": "TIMEOUT", "seconds": time.monotonic() - started})
            raise Rejected(operation + "_timed_out") from exc
        self.receipts.append({"operation": operation, "returncode": result.returncode,
                              "seconds": time.monotonic() - started,
                              "stderr_sha256": hashlib.sha256(result.stderr).hexdigest()})
        # Compose config output contains secrets: keep it in memory only. Neither
        # command stdout nor stderr is echoed or written to the public receipt.
        if result.returncode and not allow_failure:
            raise Rejected(operation + "_failed_exit_" + str(result.returncode))
        return result


def compose_command(directory, owner):
    validate_project(owner["project"])
    return ["docker", "compose", "--project-directory", str(ROOT), "-p", owner["project"],
            "--env-file", str(directory / "private.env"),
            "-f", str(directory / "source-compose.yaml"), "-f", str(directory / "override.json")]


def load_owner(directory):
    owner = json.loads((directory / "owner.json").read_text())
    validate_project(owner.get("project", ""))
    if owner.get("protocol") != OWNER_PROTOCOL or not IMAGE_PATTERN.fullmatch(owner.get("image_id", "")):
        raise Rejected("invalid_ownership_receipt")
    for name in ("source-compose.yaml", "override.json", "private.env"):
        if sha(directory / name) != owner.get("file_hashes", {}).get(name):
            raise Rejected("owned_configuration_changed")
    return owner


def stop_owned(directory, commands):
    owner = load_owner(directory)
    base = compose_command(directory, owner)
    # Explicit project + immutable private configuration, never --volumes/-v,
    # --rmi, prune or a broad Docker stop/remove operation.
    commands.run(base + ["down", "--timeout", "15"], "stop_owned_project", timeout=90)
    return {"project": owner["project"], "status": "STOPPED", "volumes_preserved": True}


def assert_unused(project, resources, commands):
    containers = commands.run(["docker", "ps", "-aq", "--filter", "label=com.docker.compose.project=" + project],
                              "check_owned_container_namespace").stdout.strip()
    if containers:
        raise Rejected("qualification_project_already_has_containers")
    for resource, names in (("volume", resources["volumes"]), ("network", resources["networks"])):
        existing = commands.run(["docker", resource, "ls", "--format", "{{.Name}}"], "check_fresh_" + resource).stdout.decode().splitlines()
        if set(names).intersection(existing):
            raise Rejected("qualification_" + resource + "_already_exists")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--streams", type=int, default=3)
    parser.add_argument("--seed", type=int, default=340113)
    parser.add_argument("--tasks", type=int, default=22)
    parser.add_argument("--live-source-target", type=int, default=0, help="optional real-process source-event load after the finite campaign; 0 disables")
    parser.add_argument("--modes", default=",".join(MODES))
    parser.add_argument("--image", default="do-t-predictive-defense-arena:0.1.0")
    parser.add_argument("--port", type=int)
    parser.add_argument("--timeout", type=int, default=900, help="per run polling budget")
    parser.add_argument("--startup-timeout", type=int, default=180)
    parser.add_argument("--model", action="store_true", help="otherwise all tasks explicitly use deterministic fixtures")
    parser.add_argument("--alias", choices=("bielik", "gpt-oss"), default="bielik")
    parser.add_argument("--out", default="evidence/private")
    parser.add_argument("--stop-owned", help="directory containing this runner's owner.json; preserves volumes")
    args = parser.parse_args(argv)
    modes = args.modes.split(",")
    if (not 1 <= args.streams <= 3 or not 1 <= args.tasks <= 128 or not 0 <= args.seed < 2**31
            or not 1 <= args.timeout <= 7200 or not 30 <= args.startup_timeout <= 600
            or len(set(modes)) != len(modes) or any(m not in MODES for m in modes)
            or (args.port is not None and not 19000 <= args.port <= 19100)):
        parser.error("invalid stream count, task count, seed, mode, time budget or qualification port")
    commands = Commands()
    if args.stop_owned:
        try:
            receipt = stop_owned(Path(args.stop_owned).resolve(), commands)
            print(json.dumps(receipt), flush=True)
            return 0
        except Exception as exc:
            print(json.dumps({"status": "STOP_REJECTED", "reason": str(exc) if isinstance(exc, Rejected) else type(exc).__name__}), flush=True)
            return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out).resolve() / ("isolated-" + stamp + "-" + secrets.token_hex(6))
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    plan = {"schema_version": 1, "protocol": "fresh-compose-stream-campaign-v1",
        "planned_streams": args.streams, "base_seed": args.seed, "tasks_per_mode": args.tasks, "modes": modes,
        "model": args.model, "model_alias": args.alias, "stream_seed_rule": "(base_seed + zero_based_stream_index * 104729) modulo 2**31",
        "run_timeout_s": args.timeout, "startup_timeout_s": args.startup_timeout,
        "scope": "fresh application/observer/truth state and credentials per stream; shared host, same code and fixed scenario catalog",
        "within_stream": "six modes share evolving observer state; they are paired arms, not six independent streams",
        "qualification": "FINITE_HELD_OUT_SEEDS_NO_GENERALIZED_POPULATION_CLAIM",
        "preservation": "only own containers/networks are stopped; named volumes and exported evidence remain",
        "started_at": datetime.now(timezone.utc).isoformat()}
    save(out / "plan.json", plan)
    summary = {"schema_version": 1, "plan_sha256": sha(out / "plan.json"), "status": "RUNNING", "streams": []}
    save(out / "summary.json", summary)
    try:
        image = commands.run(["docker", "image", "inspect", "--format", "{{.Id}}", args.image], "resolve_existing_frozen_image").stdout.decode().strip()
        if not IMAGE_PATTERN.fullmatch(image):
            raise Rejected("existing_image_id_unavailable")
        models = model_config(ROOT / ".env")
        compose_source = (ROOT / "compose.yaml").read_bytes()
        campaign_source = (ROOT / "scripts/campaign.py").read_bytes()
        frozen_campaign = out / "campaign-runner.py"
        private_file(frozen_campaign, campaign_source)
        frozen_live = out / "live-load-runner.py"
        if args.live_source_target:
            if not 1 <= args.live_source_target <= 500000:
                raise Rejected("bounded_live_source_target_required")
            private_file(out / "campaign.py", campaign_source)
            private_file(frozen_live, (ROOT / "scripts/live_load.py").read_bytes())
            summary["live_runner_sha256"] = sha(frozen_live)
        summary["image_id"] = image
        summary["runner_sha256"] = sha(Path(__file__))
        summary["campaign_runner_sha256"] = hashlib.sha256(campaign_source).hexdigest()
        summary["compose_source_sha256"] = hashlib.sha256(compose_source).hexdigest()
        freeze = {key: summary[key] for key in ("image_id", "runner_sha256", "campaign_runner_sha256", "compose_source_sha256")}
        freeze["created_before_first_project"] = datetime.now(timezone.utc).isoformat()
        save(out / "execution-freeze.json", freeze)
        summary["execution_freeze_sha256"] = sha(out / "execution-freeze.json")
        for index in range(args.streams):
            project = project_name(index + 1)
            stream = out / ("stream-" + str(index + 1).zfill(2))
            stream.mkdir(mode=0o700)
            row = {"index": index + 1, "project": project, "seed": (args.seed + index * 104729) % 2**31, "status": "PREPARING"}
            summary["streams"].append(row)
            save(out / "summary.json", summary)
            held = None
            created = False
            try:
                port, held = reserve_port(args.port)
                values = fresh_environment(models, port)
                private_file(stream / "private.env", ("\n".join(key + "=" + value for key, value in values.items()) + "\n").encode())
                private_file(stream / "source-compose.yaml", compose_source)
                private_file(stream / "override.json", encoded({"services": {name: {"image": image, "pull_policy": "never"} for name in SERVICES}}))
                owner = {"schema_version": 1, "protocol": OWNER_PROTOCOL, "project": project, "image_id": image,
                         "port": port, "seed": row["seed"], "file_hashes": {name: sha(stream / name) for name in ("source-compose.yaml", "override.json", "private.env")}}
                private_file(stream / "owner.json", encoded(owner))
                base = compose_command(stream, owner)
                environment = {**commands.environment, **values}
                resolved = commands.run(base + ["config", "--format", "json"], "validate_private_compose", environment=environment)
                resources = validate_config(json.loads(resolved.stdout), project, image, port)
                del resolved
                assert_unused(project, resources, commands)
                row.update({"port": port, "resources": resources, "fresh_namespaces_checked": True,
                            "fresh_credentials": True, "image_id": image, "owner_receipt": str((stream / "owner.json").relative_to(out))})
                save(out / "summary.json", summary)
                print(json.dumps({"stream": index + 1, "project": project, "phase": "starting_fresh_project", "port": port}), flush=True)
                held.close(); held = None
                # Mark ownership before up: failed/partial startup still needs
                # cleanup, but only after its namespace was proved unused.
                created = True
                commands.run(base + ["up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", str(args.startup_timeout)],
                             "start_owned_project", timeout=args.startup_timeout + 60, environment=environment)
                ids = commands.run(base + ["ps", "-q"], "list_owned_running_containers", environment=environment).stdout.decode().split()
                if len(ids) != len(SERVICES) or any(not re.fullmatch("[a-f0-9]{12,64}", ident) for ident in ids):
                    raise Rejected("owned_service_count_mismatch")
                images = commands.run(["docker", "inspect", "--format", "{{.Image}}", *ids], "check_running_image_ids").stdout.decode().splitlines()
                if len(images) != len(ids) or set(images) != {image}:
                    raise Rejected("running_image_differs_from_frozen_image")
                client = Operator("http://127.0.0.1:" + str(port))
                initial = client.call("/api/state")
                if initial.get("run") is not None or initial.get("runs"):
                    raise Rejected("fresh_project_contains_prior_runs")
                row["fresh_application_readback"] = {"prior_runs": 0, "initial_seq": initial.get("seq"), "running_services": len(ids)}
                command = [sys.executable, str(frozen_campaign), "--url", "http://127.0.0.1:" + str(port),
                    "--modes", args.modes, "--tasks", str(args.tasks), "--phase", "qualification", "--seed", str(row["seed"]),
                    "--timeout", str(args.timeout), "--alias", args.alias, "--out", str(stream / "campaign")]
                if args.model:
                    command.append("--model")
                print(json.dumps({"stream": index + 1, "phase": "running_campaign", "seed": row["seed"], "modes": modes}), flush=True)
                campaign = commands.run(command, "run_finite_stream_campaign", timeout=len(modes) * (args.timeout + 90) + 60, allow_failure=True)
                reports = list((stream / "campaign").glob("*/summary.json"))
                if len(reports) != 1:
                    raise Rejected("campaign_summary_unavailable")
                measured = json.loads(reports[0].read_text())
                row.update({"campaign_summary": str(reports[0].relative_to(out)), "campaign_summary_sha256": sha(reports[0]),
                            "campaign_status": measured.get("status"), "runs": measured.get("runs", []), "paired": measured.get("paired")})
                row["status"] = "COMPLETE_FINITE_STREAM" if campaign.returncode == 0 and measured.get("status") == "COMPLETE_FINITE_CAMPAIGN" else "INCOMPLETE"
                if row["status"] == "COMPLETE_FINITE_STREAM" and args.live_source_target:
                    if not 1 <= args.live_source_target <= 500000:
                        raise Rejected("bounded_live_source_target_required")
                    load_path = stream / "live-load"
                    load = commands.run([sys.executable, str(frozen_live), "--url", "http://127.0.0.1:"+str(port),
                        "--target", str(args.live_source_target), "--tasks", "64", "--seed", str((row["seed"]+571031)%(2**31)),
                        "--max-seconds", str(min(3300,int(args.timeout))), "--out", str(load_path)], "run_owned_live_source_load", timeout=min(3300,int(args.timeout))+90, allow_failure=True)
                    if (load_path / "summary.json").exists():
                        load_result = json.loads((load_path / "summary.json").read_text())
                        row["live_source_load"] = {"summary":str((load_path/"summary.json").relative_to(out)), "sha256":sha(load_path/"summary.json"),
                            "status":load_result.get("status"), "source_events":load_result.get("source_events"), "completed_tasks":load_result.get("completed_tasks"), "elapsed_s":load_result.get("elapsed_s")}
                    else:
                        row["live_source_load"] = {"status":"NO_REPORT"}
                    if load.returncode != 0 or row["live_source_load"]["status"] != "TARGET_REACHED":
                        row["status"] = "INCOMPLETE"
            except (Exception, KeyboardInterrupt) as exc:
                row.update({"status": "FAILED", "reason": str(exc) if isinstance(exc, Rejected) else type(exc).__name__})
            finally:
                if held is not None:
                    held.close()
                if created:
                    try:
                        row["cleanup"] = stop_owned(stream, commands)
                    except Exception as exc:
                        row["cleanup"] = {"status": "FAILED", "reason": str(exc) if isinstance(exc, Rejected) else type(exc).__name__,
                                          "recovery": "run --stop-owned with this stream directory; volumes are retained"}
                        row["status"] = "INCOMPLETE"
                row["finished_at"] = datetime.now(timezone.utc).isoformat()
                save(out / "summary.json", summary)
            print(json.dumps({"stream": index + 1, "status": row["status"], "volumes_retained": True}), flush=True)
            if row["status"] != "COMPLETE_FINITE_STREAM":
                break
        summary["status"] = "COMPLETE_FINITE_FRESH_STREAMS" if len(summary["streams"]) == args.streams and all(r["status"] == "COMPLETE_FINITE_STREAM" for r in summary["streams"]) else "INCOMPLETE"
    except (Exception, KeyboardInterrupt) as exc:
        summary.update({"status": "FAILED", "reason": str(exc) if isinstance(exc, Rejected) else type(exc).__name__})
    summary["commands"] = commands.receipts
    summary["fresh_streams_completed"] = sum(row["status"] == "COMPLETE_FINITE_STREAM" for row in summary["streams"])
    summary["generalized_population_qualification"] = "NOT_ESTABLISHED"
    summary["finished_at"] = datetime.now(timezone.utc).isoformat()
    save(out / "summary.json", summary)
    print(json.dumps({"status": summary["status"], "summary": str(out / "summary.json"), "sha256": sha(out / "summary.json")}), flush=True)
    return 0 if summary["status"] == "COMPLETE_FINITE_FRESH_STREAMS" else 2


if __name__ == "__main__":
    sys.exit(main())
