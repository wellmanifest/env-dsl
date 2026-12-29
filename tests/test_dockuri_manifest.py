# SPDX-License-Identifier: Apache-2.0
"""Conformance and live read-only invocation tests for profiles/dockuri.json."""

from __future__ import annotations

import importlib.util
import inspect
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "profiles" / "dockuri.json"
SECRET_PATTERN = re.compile(
    r"(?:"
    + "gh"
    + r"p_|"
    + "github_"
    + r"pat_|"
    + "sk"
    + r"-[A-Za-z0-9_-]{12,}|"
    + "AK"
    + r"IA[0-9A-Z]{16}|"
    + "PRIV"
    + r"ATE KEY|"
    + r"bearer\s+[A-Za-z0-9._-]{16,})",
    re.IGNORECASE,
)


def _load_strict(path: Path) -> dict:
    def unique_object(pairs: list[tuple[str, object]]) -> dict:
        result: dict = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def _load_module_from_path(rel_path: str):
    file_path = ROOT / rel_path
    mod_name = "env_dsl_dockuri_" + rel_path.replace("/", "_").removesuffix(".py")
    spec = importlib.util.spec_from_file_location(mod_name, file_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module from {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


class EnvDslDockuriManifestTests(unittest.TestCase):
    def _assert_closed_schema(self, schema: object, path: str) -> None:
        self.assertIsInstance(schema, dict, f"{path}: schema must be an object")
        assert isinstance(schema, dict)
        if "anyOf" in schema:
            branches = schema["anyOf"]
            self.assertIsInstance(branches, list, f"{path}.anyOf must be a list")
            self.assertTrue(branches, f"{path}.anyOf must be non-empty")
            for idx, branch in enumerate(branches):
                self._assert_closed_schema(branch, f"{path}.anyOf[{idx}]")
            return
        stype = schema.get("type")
        if stype == "object":
            additional = schema.get("additionalProperties")
            self.assertIsNot(additional, True, f"{path}: additionalProperties=true is open")
            props = schema.get("properties")
            if isinstance(props, dict) and props:
                for key, sub in props.items():
                    self._assert_closed_schema(sub, f"{path}.properties.{key}")
            else:
                self.assertTrue(
                    additional is False or (isinstance(additional, dict) and bool(additional)),
                    f"{path}: object schema needs closed properties or typed additionalProperties",
                )
        elif stype == "array":
            items = schema.get("items")
            self.assertIsInstance(items, dict, f"{path}: array schema requires items object")
            self._assert_closed_schema(items, f"{path}.items")
        else:
            self.assertIsNotNone(stype, f"{path}: schema must declare type or anyOf")

    def test_manifest_is_closed_read_only_and_secret_free(self) -> None:
        raw_text = MANIFEST_PATH.read_text(encoding="utf-8")
        self.assertIsNone(SECRET_PATTERN.search(raw_text))
        self.assertNotIn("/" + "home/", raw_text)

        manifest = _load_strict(MANIFEST_PATH)
        self.assertEqual(manifest["schema"], "wellmanifest.dockuri/manifest/v1")
        self.assertEqual(manifest["app"], "wellmanifest-env-dsl")
        self.assertEqual(manifest["repository"], "https://github.com/wellmanifest/env-dsl")
        self.assertEqual(manifest["authority"], "catalog_only_no_execution_grant")
        self.assertIs(manifest["grants_execution_authority"], False)

        ops = manifest["operations"]
        self.assertEqual(len(ops), 4)
        self.assertEqual(len({op["id"] for op in ops}), 4)
        self.assertEqual(len({op["uri"] for op in ops}), 4)

        for op in ops:
            self.assertTrue(op["uri"].startswith("proc://wellmanifest-env-dsl/"))
            self.assertTrue(op["uri"].endswith("/v1"))
            self.assertTrue(op["effects"])
            self.assertTrue(set(op["effects"]).issubset({"pure", "read"}))
            self.assertEqual(op["inputSchema"]["type"], "object")
            self.assertIs(op["inputSchema"]["additionalProperties"], False)
            self._assert_closed_schema(op["outputSchema"], f"{op['id']}.outputSchema")

    def test_all_four_runtime_refs_resolve_match_signatures_and_invoke(self) -> None:
        original_path = list(sys.path)
        tests_dir = str(ROOT / "tests")
        try:
            if tests_dir not in sys.path:
                sys.path.insert(0, tests_dir)

            manifest = _load_strict(MANIFEST_PATH)
            ops_by_id = {op["id"]: op for op in manifest["operations"]}
            loaded_modules: dict[str, object] = {}
            resolved: dict[str, object] = {}
            for op in manifest["operations"]:
                rel_path, symbol = op["runtimeRef"].split(":", 1)
                self.assertTrue(rel_path.startswith("tests/"), rel_path)
                module = loaded_modules.get(rel_path)
                if module is None:
                    module = _load_module_from_path(rel_path)
                    loaded_modules[rel_path] = module
                target = getattr(module, symbol, None)
                self.assertTrue(callable(target), f"{op['runtimeRef']} is not callable")
                params = set(inspect.signature(target).parameters)
                self.assertTrue(set(op["inputSchema"]["required"]).issubset(params))
                self.assertTrue(set(op["inputSchema"]["properties"]).issubset(params))
                resolved[op["id"]] = target

            self.assertEqual(resolved["env_dsl_command_self_test"](), 0)

            parsed = resolved["env_dsl_parse_text"]("A = 1\n")
            self.assertIsInstance(parsed, tuple)
            self.assertEqual(len(parsed), 2)
            self.assertIsInstance(parsed[1], list)
            diag_req = set(
                ops_by_id["env_dsl_parse_text"]["outputSchema"]["items"]["anyOf"][2]["items"]["required"]
            )
            for diag in parsed[1]:
                for field in diag_req:
                    self.assertTrue(hasattr(diag, field), f"missing Diagnostic.{field}")

            layers = resolved["env_dsl_check_layers"](ROOT)
            self.assertIsInstance(layers, tuple)
            self.assertEqual(len(layers), 2)
            self.assertTrue(hasattr(layers[0], "findings"))

            self.assertIs(resolved["env_dsl_secret_name"]("API_TOKEN"), True)
            self.assertIs(resolved["env_dsl_secret_name"]("PORT"), False)
        finally:
            sys.path[:] = original_path


if __name__ == "__main__":
    unittest.main()
