"""AST architecture enforcement — positive/negative fixtures and repo gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from hlm.architecture.import_graph import validate_imports, validate_src_hlm_package
from hlm.architecture.dependencies import validate_src_hlm_dependencies

_REPO = Path(__file__).resolve().parents[2]
_PKG = _REPO / "src" / "hlm"
_FIX = Path(__file__).resolve().parent / "architecture_fixtures"


def _analyze_as(source_rel: str, fixture_path: str) -> tuple[list, object]:
    text = (_FIX / fixture_path).read_text(encoding="utf-8")
    return validate_imports([(source_rel, text)])


def test_production_src_hlm_ast_passes() -> None:
    violations, metrics = validate_src_hlm_package(_PKG)
    assert violations == [], violations
    assert metrics.policy_violations == 0
    assert metrics.legacy_edges == metrics.approved_legacy_exceptions
    assert metrics.module_cycles == []
    assert metrics.component_cycles == []


def test_legacy_contract_wrapper_empty() -> None:
    assert validate_src_hlm_dependencies(_PKG) == []


def test_negative_calculator_observability_import() -> None:
    violations, _ = _analyze_as("strategy/entry/calculator.py", "negative/calc_observability.py")
    assert any(v.rule_id == "RULE_CALCULATOR_PURITY" for v in violations)


def test_negative_calculator_legacy_runtime() -> None:
    violations, _ = _analyze_as("strategy/hedge/calculator.py", "negative/calc_legacy_runtime.py")
    assert any(v.rule_id in {"RULE_LEGACY_RUNTIME", "RULE_LEGACY_NOT_ALLOWED"} for v in violations)


def test_negative_nested_legacy_import() -> None:
    violations, _ = _analyze_as("core/models/session.py", "negative/nested_legacy_disallowed.py")
    assert any(v.rule_id == "RULE_LEGACY_NOT_ALLOWED" for v in violations)


def test_positive_coordinator_evaluate_without_legacy_bridge() -> None:
    violations, _ = _analyze_as(
        "core/trading_manager/decide.py",
        "positive/bridge_legacy_facade_pattern.py",
    )
    assert violations == []


def test_negative_unapproved_legacy_bridge() -> None:
    violations, _ = _analyze_as(
        "core/state_machine/facade.py", "negative/bridge_legacy_wrong_module.py"
    )
    assert any(v.rule_id in {"RULE_LEGACY_NOT_ALLOWLISTED", "RULE_FORBIDDEN_LEGACY"} for v in violations)


def test_positive_relative_and_alias() -> None:
    violations, _ = _analyze_as("strategy/entry/calculator.py", "positive/relative_and_alias.py")
    assert violations == []


def test_negative_two_module_cycle() -> None:
    text_a = (_FIX / "negative/cycle_two_modules/a.py").read_text(encoding="utf-8")
    text_b = (_FIX / "negative/cycle_two_modules/b.py").read_text(encoding="utf-8")
    violations, metrics = validate_imports(
        [
            ("architecture/_fixture_a.py", text_a),
            ("architecture/_fixture_b.py", text_b),
        ]
    )
    assert any(v.rule_id == "RULE_MODULE_CYCLE" for v in violations)
    assert len(metrics.module_cycles) >= 1


def test_negative_three_component_cycle() -> None:
    files = []
    for name in ("x_calc.py", "y_calc.py", "z_calc.py"):
        rel = {
            "x_calc.py": "strategy/entry/calculator.py",
            "y_calc.py": "strategy/rehedge/calculator.py",
            "z_calc.py": "strategy/hedge/calculator.py",
        }[name]
        files.append((rel, (_FIX / f"negative/cycle_three_components/{name}").read_text(encoding="utf-8")))
    violations, metrics = validate_imports(files)
    assert any(v.rule_id == "RULE_COMPONENT_CYCLE" for v in violations)
    assert any(len(c) >= 3 for c in metrics.component_cycles)


def test_negative_dynamic_unresolved() -> None:
    violations, _ = _analyze_as("architecture/policy.py", "negative/dynamic_unresolved.py")
    assert any(v.rule_id == "RULE_DYNAMIC_UNRESOLVED" for v in violations)


def test_positive_dynamic_resolved() -> None:
    violations, _ = _analyze_as("architecture/policy.py", "positive/dynamic_resolved.py")
    assert violations == []


def test_type_checking_orchestration_import_exempt_layer() -> None:
    violations, _ = _analyze_as("core/commands/trading.py", "positive/type_checking_layer.py")
    assert not any(v.rule_id == "RULE_LAYER_UPWARD" for v in violations)


def test_type_checking_calculator_still_forbids_legacy() -> None:
    violations, _ = _analyze_as("strategy/entry/calculator.py", "negative/type_checking_legacy_calc.py")
    assert any(v.rule_id == "RULE_LEGACY_RUNTIME" for v in violations)