# Verification: ticket-015

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_dockuri_manifest.py -v`: `OK` (zero skips).
- `ruff check tests/test_dockuri_manifest.py`: `All checks passed!`.
- CoTutorial `04be0a6` `_classify_output_schema` over `profiles/dockuri.json`: `4` operations, `nonClosed: []`.
- `PYTHONDONTWRITEBYTECODE=1 ./project/governance-check.sh`: `GOV-PASS: passed (0 errors, 0 warnings)`.
- Authority invariants preserved: `authority: "catalog_only_no_execution_grant"`, `grants_execution_authority: false`, zero edits to `tests/env_dsl_*.py`.
