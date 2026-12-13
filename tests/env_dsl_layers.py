"""Validation-layer contract checker and emitted-code audit for Env DSL."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from env_dsl_io import ENVIRONMENT, EXTENDS, NAMESPACE, VERSION, read_regular_bytes

LAYERS: tuple[str, ...] = ("L0", "L1", "L2", "L3", "L4", "L5", "L6")
REGISTRY_SCHEMA = "wellmanifest.dsl/validation-layers/v1"
REGISTRY_RELATIVE = "spec/validation-layers.json"
CODE_RE = re.compile(r"^ENV-[A-Z]+(?:-[A-Z]+)?-[0-9]{3}$")
EMITTED_RE = re.compile(r'"(ENV-[A-Z]+(?:-[A-Z]+)?-[0-9]{3})"')
SEVERITIES = frozenset({"critical", "error", "warning"})
MAX_REGISTRY_BYTES = 262_144
MIN_SENTENCE = 12
SOURCE_FILES = ("env_dsl_io.py", "env_dsl_check.py", "env_dsl_expr.py")


class LayerContractError(Exception):
    """Raised when the validation-layer registry cannot be safely loaded."""


@dataclass(frozen=True)
class LayerFinding:
    code: str
    message: str
    path: str = REGISTRY_RELATIVE


class LayerReport:
    """Deterministic report for validation-layer checks and emitted-code audits."""

    def __init__(self) -> None:
        self.findings: list[LayerFinding] = []

    def error(self, code: str, message: str, path: str = REGISTRY_RELATIVE) -> None:
        self.findings.append(LayerFinding(code=code, message=message, path=path))

    def extend(self, other: LayerReport) -> None:
        self.findings.extend(other.findings)

    @property
    def failed(self) -> bool:
        return bool(self.findings)

    def has_code(self, code: str) -> bool:
        return any(item.code == code for item in self.findings)

    def render(self, fmt: str = "text", audit: dict[str, Any] | None = None) -> str:
        if fmt == "json":
            payload: dict[str, Any] = {
                "schema": "wellmanifest.env/validation-layers-report/v1",
                "status": "failed" if self.failed else "passed",
                "errorCount": len(self.findings),
                "findings": [asdict(item) for item in self.findings],
            }
            if audit is not None:
                payload["audit"] = audit
            return json.dumps(payload, indent=2, sort_keys=True, allow_nan=False)
        lines = (
            [f"ENV-DSL LAYERS FAIL: {len(self.findings)} error(s)"]
            + [f"{i.code} {i.path}: {i.message}" for i in self.findings]
            if self.failed
            else ["ENV-DSL LAYERS PASS: passed (0 errors)"]
        )
        if audit is not None:
            lines.append(
                "audit: emitted={} registered={} declaredDebt={} unexpected={} "
                "unresolved={} unemittedRules={}".format(
                    len(audit["emitted"]),
                    len(audit["registered"]),
                    len(audit["declaredUnregistered"]),
                    len(audit["unexpected"]),
                    len(audit["unresolved"]),
                    len(audit["unemittedRules"]),
                )
            )
        return "\n".join(lines)


def _reject_dup_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate JSON key: {k}")
        out[k] = v
    return out


def _reject_nan_const(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant: {token}")


def load_registry(root: Path) -> dict[str, Any]:
    """Read spec/validation-layers.json through symlink-safe strict JSON I/O."""
    try:
        raw = read_regular_bytes(root / REGISTRY_RELATIVE, max_bytes=MAX_REGISTRY_BYTES)
    except OSError as exc:
        raise LayerContractError(f"cannot read registry: {exc}") from exc
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_dup_keys,
            parse_constant=_reject_nan_const,
        )
    except (UnicodeError, ValueError) as exc:
        raise LayerContractError(f"registry is not strict JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise LayerContractError("registry must be a JSON object")
    return data


def _document_text(fixture: Any) -> str:
    if not isinstance(fixture, dict) or not isinstance(fixture.get("document"), str):
        raise TypeError("fixture requires string 'document'")
    return fixture["document"]


def check_parse_text(root: Path, fixture: Any) -> list[str]:
    """Run parse_text on an inline document fixture."""
    del root
    from env_dsl_check import parse_text

    _, diagnostics = parse_text(_document_text(fixture))
    return sorted({d.code for d in diagnostics})


def check_merge_documents(root: Path, fixture: Any) -> list[str]:
    """Run parse_text + merge_documents on an inline documents array fixture."""
    del root
    from env_dsl_check import parse_text
    from env_dsl_io import merge_documents

    raw_docs = fixture.get("documents") if isinstance(fixture, dict) else None
    if (
        not isinstance(raw_docs, list)
        or not raw_docs
        or not all(isinstance(item, str) for item in raw_docs)
    ):
        raise TypeError("merge_documents fixture requires non-empty string list")
    docs, codes = [], set()
    for raw in raw_docs:
        doc, diags = parse_text(raw)
        codes.update(d.code for d in diags)
        if doc is not None:
            docs.append(doc)
    if codes:
        return sorted(codes)
    _, merge_diags = merge_documents(docs)
    return sorted({d.code for d in merge_diags})


def check_evaluate_constants(root: Path, fixture: Any) -> list[str]:
    """Run parse_text + evaluate_constants on an inline document fixture."""
    del root
    from env_dsl_check import evaluate_constants, parse_text

    doc, diags = parse_text(_document_text(fixture))
    if diags or doc is None:
        return sorted({d.code for d in diags})
    meta = {
        VERSION: doc.version,
        NAMESPACE: doc.namespace,
        ENVIRONMENT: doc.environment,
    }
    if doc.extends:
        meta[EXTENDS] = doc.extends
    _, eval_diags = evaluate_constants(doc.constants, meta, doc.path)
    return sorted({d.code for d in eval_diags})


CHECKS: dict[str, Callable[[Path, Any], list[str]]] = {
    "parse_text": check_parse_text,
    "merge_documents": check_merge_documents,
    "evaluate_constants": check_evaluate_constants,
}


def _validate_rule(rule: Any, seen: set[str]) -> LayerReport:
    report = LayerReport()
    if not isinstance(rule, dict):
        report.error("DSL-SCHEMA-001", "each rule must be an object")
        return report
    expected = {"id", "severity", "proves", "remediation", "checker", "fixtures"}
    if set(rule) != expected:
        report.error("DSL-FIELDS-001", f"rule declares only {sorted(expected)}")
        return report
    code = rule.get("id")
    if not isinstance(code, str) or not CODE_RE.match(code):
        report.error("DSL-TOKEN-001", f"rule id {code!r} must match ENV-*-NNN")
    elif code in seen:
        report.error("DSL-TOKEN-002", f"rule id {code} is declared twice")
    else:
        seen.add(code)
    if rule.get("severity") not in SEVERITIES:
        report.error("DSL-SCHEMA-001", f"rule {code} has invalid severity")
    for field in ("proves", "remediation"):
        val = rule.get(field)
        if not isinstance(val, str) or len(val) < MIN_SENTENCE:
            report.error("DSL-SCHEMA-001", f"rule {code} {field} is too short")
    if rule.get("checker") not in CHECKS:
        report.error("DSL-SCHEMA-001", f"rule {code} has unknown checker")
    fixtures = rule.get("fixtures")
    if not isinstance(fixtures, dict) or set(fixtures) != {"accept", "reject"}:
        report.error("DSL-SCHEMA-001", f"rule {code} needs accept and reject fixtures")
        return report
    if not all(isinstance(v, dict) and v for v in fixtures.values()):
        report.error("DSL-SCHEMA-001", f"rule {code} fixtures must be non-empty dicts")
    if fixtures.get("accept") == fixtures.get("reject"):
        report.error("DSL-FIXTURE-002", f"rule {code} accept and reject must differ")
    return report


def _validate_audit(audit: Any, declared_set: set[str], report: LayerReport) -> None:
    if not isinstance(audit, dict) or set(audit) - {
        "declaredUnregistered",
        "missingLayers",
    }:
        report.error("DSL-FIELDS-001", "unexpected audit field")
        return
    debt = audit.get("declaredUnregistered")
    if "declaredUnregistered" in audit:
        if not isinstance(debt, list) or not all(
            isinstance(c, str) and CODE_RE.match(c) for c in debt
        ):
            report.error("DSL-SCHEMA-001", "invalid declaredUnregistered entry")
        elif len(set(debt)) != len(debt):
            report.error("DSL-TOKEN-002", "duplicate declaredUnregistered code")
    missing = audit.get("missingLayers")
    if "missingLayers" in audit:
        if (
            not isinstance(missing, dict)
            or not set(missing) <= set(LAYERS)
            or not all(
                isinstance(v, str) and len(v) >= MIN_SENTENCE for v in missing.values()
            )
        ):
            report.error("DSL-SCHEMA-001", "invalid audit.missingLayers")
        elif set(missing) & declared_set:
            report.error("DSL-SCHEMA-001", "audit.missingLayers lists declared layer")


def validate_registry(root: Path, registry: dict[str, Any]) -> LayerReport:
    """Validate the layer registry structure, ordering, and missing-layer reasons."""
    del root
    report = LayerReport()
    if set(registry) - {"schema", "layers", "audit"}:
        report.error("DSL-FIELDS-001", "unexpected top-level registry key")
        return report
    if registry.get("schema") != REGISTRY_SCHEMA or not isinstance(
        registry.get("layers"), list
    ):
        report.error("DSL-SCHEMA-001", "registry requires valid schema and layers list")
        return report
    layers = registry["layers"]
    if not layers:
        report.error("DSL-COVERAGE-001", "registry.layers must declare >= 1 layer")
        return report

    declared = [lyr.get("id") for lyr in layers if isinstance(lyr, dict)]
    unknown = [lid for lid in declared if lid not in LAYERS]
    if unknown:
        report.error("DSL-COVERAGE-001", f"declared layers must be in {LAYERS}")
    if len(set(declared)) != len(declared):
        report.error("DSL-COVERAGE-001", "a layer is declared twice")
    if not unknown and declared != sorted(declared, key=LAYERS.index):
        report.error("DSL-COVERAGE-001", "declared layers out of canonical order")

    raw_audit = registry.get("audit")
    missing_map = raw_audit.get("missingLayers") if isinstance(raw_audit, dict) else {}
    missing_map = missing_map if isinstance(missing_map, dict) else {}
    valid_declared = {lid for lid in declared if lid in LAYERS}
    for missing in sorted(set(LAYERS) - valid_declared, key=LAYERS.index):
        reason = missing_map.get(missing)
        if not isinstance(reason, str) or len(reason) < MIN_SENTENCE:
            report.error("DSL-COVERAGE-003", f"layer {missing} missing without reason")

    seen: set[str] = set()
    for lyr in layers:
        if not isinstance(lyr, dict):
            report.error("DSL-SCHEMA-001", "each layer must be an object")
            continue
        if set(lyr) != {"id", "order", "proves", "rules"}:
            report.error("DSL-FIELDS-001", "layer declares only id/order/proves/rules")
        lid, order = lyr.get("id"), lyr.get("order")
        if lid in LAYERS and (
            isinstance(order, bool)
            or not isinstance(order, int)
            or order != LAYERS.index(lid)
        ):
            report.error("DSL-SCHEMA-001", f"layer {lid} order mismatch")
        if not isinstance(lyr.get("proves"), str) or len(lyr["proves"]) < MIN_SENTENCE:
            report.error("DSL-SCHEMA-001", "layer.proves is too short")
        rules = lyr.get("rules")
        if not isinstance(rules, list) or not rules:
            report.error("DSL-COVERAGE-001", f"layer {lid} has no rule")
            continue
        for rule in rules:
            report.extend(_validate_rule(rule, seen))
    if "audit" in registry:
        _validate_audit(raw_audit, valid_declared, report)
    return report


def run_rule_fixtures(root: Path, registry: dict[str, Any]) -> LayerReport:
    """Execute every rule fixture pair: accept is silent, reject emits its code."""
    report = LayerReport()
    for lyr in registry.get("layers") or []:
        if not isinstance(lyr, dict):
            continue
        for rule in lyr.get("rules") or []:
            if not isinstance(rule, dict):
                continue
            code = rule.get("id")
            checker = CHECKS.get(rule.get("checker") or "")
            fixtures = rule.get("fixtures")
            if checker is None or not isinstance(fixtures, dict):
                continue
            for kind, expected in (("accept", []), ("reject", [code])):
                try:
                    fired = checker(root, fixtures[kind])
                except (KeyError, TypeError) as exc:
                    report.error("DSL-FIXTURE-001", f"rule {code} {kind}: {exc}")
                    continue
                if fired != expected:
                    msg = f"rule {code} {kind} got {fired}, expected {expected}"
                    report.error("DSL-FIXTURE-001", msg)
    return report


def emitted_codes(root: Path) -> dict[str, list[str]]:
    """Collect emitted ENV-*-NNN string literals from core Env DSL modules."""
    found: dict[str, list[str]] = {}
    for name in SOURCE_FILES:
        text = (root / "tests" / name).read_text(encoding="utf-8")
        for code in EMITTED_RE.findall(text):
            found.setdefault(code, []).append(name)
    return found


def registered_codes(registry: dict[str, Any]) -> list[str]:
    """Return all rule ids registered across declared layers."""
    return [
        rule["id"]
        for lyr in (registry.get("layers") or [])
        if isinstance(lyr, dict)
        for rule in (lyr.get("rules") or [])
        if isinstance(rule, dict) and isinstance(rule.get("id"), str)
    ]


def audit_emitted_codes(root: Path, registry: dict[str, Any]) -> dict[str, Any]:
    """Compare emitted ENV-* literals against registered rules in both directions."""
    emitted, registered = emitted_codes(root), registered_codes(registry)
    audit_sec = registry.get("audit")
    raw_debt = (
        audit_sec.get("declaredUnregistered") if isinstance(audit_sec, dict) else None
    )
    declared = sorted(raw_debt or [])
    unreg = sorted(set(emitted) - set(registered))
    return {
        "emitted": sorted(emitted),
        "registered": sorted(registered),
        "unregistered": unreg,
        "declaredUnregistered": declared,
        "unexpected": sorted(set(unreg) - set(declared)),
        "unresolved": sorted(set(declared) - set(unreg)),
        "unemittedRules": sorted(set(registered) - set(emitted)),
    }


def _audit_report(audit: dict[str, Any]) -> LayerReport:
    report = LayerReport()
    if audit["unexpected"]:
        report.error("DSL-AUDIT-001", f"unregistered codes: {audit['unexpected']}")
    if audit["unresolved"]:
        report.error("DSL-AUDIT-002", f"stale debt: {audit['unresolved']}")
    if audit["unemittedRules"]:
        report.error("DSL-AUDIT-003", f"unemitted rules: {audit['unemittedRules']}")
    return report


def check_layers(
    root: Path, *, audit: bool = False
) -> tuple[LayerReport, dict[str, Any] | None]:
    """Run full validation-layer contract and optional emitted-code audit."""
    report = LayerReport()
    try:
        registry = load_registry(root)
    except LayerContractError as exc:
        report.error("DSL-SCHEMA-001", str(exc))
        return report, None
    report.extend(validate_registry(root, registry))
    if report.failed:
        return report, None
    report.extend(run_rule_fixtures(root, registry))
    audit_data = audit_emitted_codes(root, registry)
    if audit:
        report.extend(_audit_report(audit_data))
    return report, (audit_data if audit else None)


def command_layers(root: Path, *, audit: bool = False, fmt: str = "text") -> int:
    """CLI handler for `env_dsl_check.py layers`."""
    report, audit_data = check_layers(root, audit=audit)
    print(report.render(fmt=fmt, audit=audit_data))
    return 1 if report.failed else 0


def run_layer_self_tests(root: Path) -> list[str]:
    """Verify mutation sensitivity for the validation-layer contract."""
    failures: list[str] = []
    reg = load_registry(root)
    if validate_registry(root, reg).failed or run_rule_fixtures(root, reg).failed:
        failures.append("committed validation-layers registry failed self-check")

    swapped = copy.deepcopy(reg)
    fx = swapped["layers"][0]["rules"][0]["fixtures"]
    fx["accept"], fx["reject"] = fx["reject"], fx["accept"]
    if not run_rule_fixtures(root, swapped).has_code("DSL-FIXTURE-001"):
        failures.append("swapped fixtures were accepted")

    reordered = copy.deepcopy(reg)
    reordered["layers"] = list(reversed(reordered["layers"]))
    if not validate_registry(root, reordered).has_code("DSL-COVERAGE-001"):
        failures.append("out-of-order layers were accepted")

    missing = copy.deepcopy(reg)
    missing["audit"]["missingLayers"].pop("L0")
    if not validate_registry(root, missing).has_code("DSL-COVERAGE-003"):
        failures.append("omitted layer without reason was accepted")

    subset = copy.deepcopy(reg)
    subset["layers"] = [lyr for lyr in subset["layers"] if lyr["id"] != "L5"]
    subset["audit"]["missingLayers"]["L5"] = "Proves subset omission reason works."
    if validate_registry(root, subset).failed:
        failures.append("omitted layer with reason was rejected")

    unreg = copy.deepcopy(subset)
    if not _audit_report(audit_emitted_codes(root, unreg)).has_code("DSL-AUDIT-001"):
        failures.append("unregistered emitted code passed audit")
    return failures
