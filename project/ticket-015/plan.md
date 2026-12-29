# Plan: ticket-015

Close both non-closed `outputSchema` definitions in `profiles/dockuri.json` (`env_dsl_parse_text`, `env_dsl_check_layers`) and add recursive `_assert_closed_schema` plus live `Diagnostic`/`LayerReport` shape parity tests in `tests/test_dockuri_manifest.py`.
