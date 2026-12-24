"""Tests for Env DSL validation-layer contract, emitted-code audit, and manifest pins."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from env_dsl_layers import (
    audit_emitted_codes,
    check_layers,
    load_registry,
    run_layer_self_tests,
    validate_registry,
)


class EnvDslLayersTests(unittest.TestCase):
    def test_committed_registry_and_audit_pass(self) -> None:
        registry = load_registry(ROOT)
        self.assertFalse(validate_registry(ROOT, registry).failed)
        report, audit = check_layers(ROOT, audit=True)
        self.assertFalse(report.failed, report.render())
        self.assertIsNotNone(audit)
        assert audit is not None
        self.assertEqual(5, len(audit["emitted"]))
        self.assertEqual(5, len(audit["registered"]))
        self.assertEqual([], audit["declaredUnregistered"])
        self.assertEqual([], audit["unexpected"])
        self.assertEqual([], audit["unresolved"])
        self.assertEqual([], audit["unemittedRules"])
        self.assertEqual(audit, audit_emitted_codes(ROOT, registry))

    def test_layer_mutation_self_tests_pass(self) -> None:
        self.assertEqual([], run_layer_self_tests(ROOT))

    def test_cli_layers_text_and_json_pass(self) -> None:
        text_proc = subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "tests" / "env_dsl_check.py"),
                "layers",
                "--audit",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, text_proc.returncode, text_proc.stderr + text_proc.stdout)
        self.assertIn("ENV-DSL LAYERS PASS: passed (0 errors)", text_proc.stdout)
        self.assertIn(
            "audit: emitted=5 registered=5 declaredDebt=0 unexpected=0 unresolved=0 unemittedRules=0",
            text_proc.stdout,
        )

        json_proc = subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "tests" / "env_dsl_check.py"),
                "layers",
                "--audit",
                "--format",
                "json",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, json_proc.returncode, json_proc.stderr + json_proc.stdout)
        payload = json.loads(json_proc.stdout)
        self.assertEqual("passed", payload["status"])
        self.assertEqual(0, payload["errorCount"])
        self.assertEqual([], payload["audit"]["unexpected"])

    def test_manifest_pins_artifacts_and_validation_layers_schema(self) -> None:
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        by_path = {entry["path"]: entry for entry in manifest["artifacts"]}
        for rel in (
            "spec/validation-layers.json",
            "tests/env_dsl_layers.py",
            "tests/test_env_dsl_layers.py",
            "tests/env_dsl_check.py",
        ):
            self.assertIn(rel, by_path)
            digest = "sha256:" + hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
            self.assertEqual(digest, by_path[rel]["digest"], rel)

        lock_entry = manifest["standardsLock"]["entries"][0]
        self.assertEqual("wellmanifest.dsl", lock_entry["standard"])
        self.assertEqual(
            "c9b44856168e80a0738342d0551c0f2ff64012c2", lock_entry["revision"]
        )
        contracts = {item["ref"]: item["digest"] for item in lock_entry["contracts"]}
        self.assertEqual(
            "sha256:07830b7e33a6e4d18b0fbdced7def27774f940f0b7bd5e43c1d119813418c82f",
            contracts.get(
                "https://wellmanifest.com/schemas/dsl/validation-layers.v1.json"
            ),
        )

    def test_new_layer_modules_respect_line_budget(self) -> None:
        for mod_name in ("env_dsl_layers.py", "test_env_dsl_layers.py"):
            lines = len(
                (ROOT / "tests" / mod_name).read_text(encoding="utf-8").splitlines()
            )
            self.assertLess(lines, 500, f"{mod_name} has {lines} lines")


if __name__ == "__main__":
    unittest.main()
