"""Ownership and secret-handling gates; these tests never invoke Docker."""
import copy
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import isolated_campaign as ic


PROJECT = "arena-qual-20261214t120000-0123456789ab-s01"
IMAGE = "sha256:" + "a" * 64


def config(project=PROJECT):
    result = {"name": project, "services": {},
        "volumes": {"world-data": {"name": project + "_world-data"}},
        "networks": {"fabric": {"name": project + "_fabric", "internal": True}}}
    for service in ic.SERVICES:
        result["services"][service] = {"image": IMAGE, "read_only": True, "cap_drop": ["ALL"], "networks": {"fabric": {}}}
    result["services"]["world"]["volumes"] = [{"type": "volume", "source": "world-data", "target": "/data"}]
    result["services"]["gateway"]["ports"] = [{"host_ip": "127.0.0.1", "published": "19000", "target": 8080}]
    return result


class IsolatedCampaignTests(unittest.TestCase):
    def test_project_pattern_never_accepts_main_or_shell_fragments(self):
        ic.validate_project(PROJECT)
        for value in ("do-t-predictive-defense-arena", "arena-qual-main", PROJECT + ";true", PROJECT + "\n"):
            with self.assertRaises(ic.Rejected):
                ic.validate_project(value)

    def test_fresh_credentials_are_disjoint_and_world_mapping_is_consistent(self):
        a = ic.fresh_environment(ic.MODEL_DEFAULTS, 19000)
        b = ic.fresh_environment(ic.MODEL_DEFAULTS, 19001)
        a_tokens = {v for k, v in a.items() if k.endswith("_TOKEN")}
        b_tokens = {v for k, v in b.items() if k.endswith("_TOKEN")}
        self.assertFalse(a_tokens.intersection(b_tokens))
        self.assertEqual(len(ic.ROLES) + 2, len(a_tokens))
        identities = json.loads(a["WORLD_IDENTITIES_JSON"])
        for role, token in identities.items():
            self.assertEqual(token, a[role.upper().replace("-", "_") + "_TOKEN"])

    def test_model_reader_copies_only_existing_destinations(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / ".env"
            path.write_text("OPERATOR_TOKEN=private-secret\nBIELIK_URL=http://host.docker.internal:18772/v1\n")
            result = ic.model_config(path)
            self.assertEqual(set(ic.MODEL_DEFAULTS), set(result))
            self.assertNotIn("private-secret", json.dumps(result))
            path.write_text("BIELIK_URL=http://${SECRET}/v1\n")
            with self.assertRaises(ic.Rejected):
                ic.model_config(path)

    def test_valid_config_and_reject_shared_volume_or_network(self):
        good = config()
        result = ic.validate_config(good, PROJECT, IMAGE, 19000)
        self.assertEqual([PROJECT + "_world-data"], result["volumes"])
        for category in ("volumes", "networks"):
            bad = copy.deepcopy(good)
            first = next(iter(bad[category].values()))
            first["name"] = "do-t-predictive-defense-arena_shared"
            with self.assertRaises(ic.Rejected):
                ic.validate_config(bad, PROJECT, IMAGE, 19000)

    def test_reject_bind_mount_host_network_public_port_and_mutable_image(self):
        for change in ("bind", "host", "public", "image", "privileged", "container_name"):
            bad = config()
            if change == "bind": bad["services"]["world"]["volumes"][0]["type"] = "bind"
            if change == "host": bad["services"]["world"]["network_mode"] = "host"
            if change == "public": bad["services"]["gateway"]["ports"][0]["host_ip"] = "0.0.0.0"
            if change == "image": bad["services"]["world"]["image"] = "app:latest"
            if change == "privileged": bad["services"]["world"]["privileged"] = True
            if change == "container_name": bad["services"]["world"]["container_name"] = "main-world"
            with self.subTest(change=change), self.assertRaises(ic.Rejected):
                ic.validate_config(bad, PROJECT, IMAGE, 19000)

    def test_command_receipt_never_exports_command_output_or_credentials(self):
        runner = ic.Commands({"COMPOSE_PROJECT_NAME": "main", "PATH": "/bin"})
        completed = subprocess.CompletedProcess([], 3, b"PRIVATE_CONFIG_AND_SECRET", b"PASSWORD=secret")
        with patch.object(ic.subprocess, "run", return_value=completed):
            with self.assertRaises(ic.Rejected):
                runner.run(["docker", "compose", "config"], "private_config")
        self.assertNotIn("COMPOSE_PROJECT_NAME", runner.environment)
        self.assertNotIn("secret", json.dumps(runner.receipts))
        self.assertNotIn("PRIVATE_CONFIG", json.dumps(runner.receipts))

    def owner(self, directory):
        for filename in ("private.env", "source-compose.yaml", "override.json"):
            ic.private_file(directory / filename, b"test fixture")
        owner = {"protocol": ic.OWNER_PROTOCOL, "project": PROJECT, "image_id": IMAGE,
                 "file_hashes": {name: ic.sha(directory / name) for name in ("private.env", "source-compose.yaml", "override.json")}}
        ic.private_file(directory / "owner.json", ic.encoded(owner))
        return owner

    def test_stop_only_owned_project_without_removing_volumes(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.owner(directory)
            calls = []
            commands = SimpleNamespace(run=lambda args, *a, **k: calls.append(args))
            result = ic.stop_owned(directory, commands)
            self.assertTrue(result["volumes_preserved"])
            self.assertEqual(["down", "--timeout", "15"], calls[0][-3:])
            self.assertEqual(PROJECT, calls[0][calls[0].index("-p") + 1])
            for flag in ("-v", "--volumes", "--rmi", "prune"):
                self.assertNotIn(flag, calls[0])
            if os.name != "nt":
                self.assertEqual(0o600, (directory / "private.env").stat().st_mode & 0o777)

    def test_changed_ownership_configuration_rejects_stop_before_docker(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.owner(directory)
            (directory / "override.json").write_text("changed")
            calls = []
            with self.assertRaises(ic.Rejected):
                ic.stop_owned(directory, SimpleNamespace(run=lambda *a, **k: calls.append(a)))
            self.assertFalse(calls)

    def test_existing_named_volume_prevents_freshness_claim(self):
        def fake(args, operation, **kwargs):
            value = (PROJECT + "_world-data\n").encode() if operation == "check_fresh_volume" else b""
            return SimpleNamespace(stdout=value)
        resources = ic.validate_config(config(), PROJECT, IMAGE, 19000)
        with self.assertRaises(ic.Rejected):
            ic.assert_unused(PROJECT, resources, SimpleNamespace(run=fake))

    def test_partial_start_failure_stops_only_new_project(self):
        calls = []
        class FakeCommands:
            environment = {}
            receipts = []
            def run(self, args, operation, **kwargs):
                calls.append((args, operation))
                if operation == "resolve_existing_frozen_image":
                    return SimpleNamespace(stdout=IMAGE.encode())
                if operation == "validate_private_compose":
                    project = args[args.index("-p") + 1]
                    return SimpleNamespace(stdout=json.dumps(config(project)).encode())
                if operation == "start_owned_project":
                    raise ic.Rejected("controlled_start_failure")
                return SimpleNamespace(stdout=b"", returncode=0)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "scripts").mkdir()
            (root / "scripts/campaign.py").write_text("# fixture")
            (root / "compose.yaml").write_text("name: do-t-predictive-defense-arena\n")
            held = SimpleNamespace(close=lambda: None)
            with patch.object(ic, "ROOT", root), patch.object(ic, "Commands", FakeCommands), patch.object(ic, "reserve_port", return_value=(19000, held)), redirect_stdout(io.StringIO()):
                code = ic.main(["--streams", "1", "--out", str(root / "results")])
            self.assertEqual(2, code)
        stops = [args for args, operation in calls if operation == "stop_owned_project"]
        self.assertEqual(1, len(stops))
        self.assertTrue(stops[0][stops[0].index("-p") + 1].startswith("arena-qual-"))
        self.assertNotIn("-v", stops[0])
        up = next(args for args, operation in calls if operation == "start_owned_project")
        self.assertIn("--no-build", up)
        self.assertEqual("never", up[up.index("--pull") + 1])


if __name__ == "__main__":
    unittest.main()
