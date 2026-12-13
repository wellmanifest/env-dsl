# Ticket 011: Adopt wellmanifest validation layers contract in env-dsl

- **ID**: ticket-011
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-13

## Goal and scope

Adopt the `wellmanifest.dsl/validation-layers/v1` contract in `wellmanifest/env-dsl`:

- `spec/validation-layers.json`: registers the 5 emitted `ENV-*-001` codes across layers `L2`–`L6` (`ENV-SYNTAX-001`, `ENV-SEMANTIC-001`, `ENV-LAYER-001`, `ENV-EXPRESSION-001`, `ENV-SECURITY-001` with `critical` severity), with explicit `audit.missingLayers` rationales for `L0` and `L1`.
- `tests/env_dsl_layers.py`: dependency-free stdlib validator, inline fixture runner (`parse_text`, `merge_documents`, `evaluate_constants`), emitted-code audit, and mutation self-tests (< 500 lines).
- `tests/env_dsl_check.py`: adds `layers [--audit] [--format {text,json}]` while remaining under the 500-line per-module budget.
- `tests/test_env_dsl_layers.py`: unittest suite verifying registry validation, emitted-code audit (`5/5`), mutation self-tests, CLI output, manifest artifact digests, and `standardsLock` pins.
- `dsl-manifest.json`: pins `wellmanifest.dsl` `98e2be012194840a458ecaa46c2bd6e9b5f9e006` and `validation-layers.v1.json` (`sha256:30abae9e2a51e2a4380311eabc8e363762fde55900ce06c768c950e0858b4ff1`), updates `tests/env_dsl_check.py`, adds new artifacts, and registers `layers --audit` in conformance commands.

## Acceptance criteria

- [x] AC-01: `spec/validation-layers.json` validates against `validation-layers.v1.json` and covers all 5 emitted `ENV-*-001` codes across `L2`–`L6` with stated `L0`–`L1` rationales.
- [x] AC-02: `python3 tests/env_dsl_check.py layers --audit` passes with `emitted=5 registered=5 declaredDebt=0 unexpected=0 unresolved=0 unemittedRules=0`.
- [x] AC-03: All `unittest` tests pass (`test_env_dsl.py` + `test_env_dsl_layers.py`) and every test/checker module stays under 500 lines.
- [x] AC-04: `dsl_check.py validate --root . dsl-manifest.json` and `./project/governance-check.sh --base origin/main` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 60 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
