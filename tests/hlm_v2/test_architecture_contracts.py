"""Architecture contract tests (Phase 1a)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hlm.architecture.dependencies import (
    load_legacy_mutual_import_baseline,
    load_persistence_writers_baseline,
    scan_legacy_mutual_imports,
    validate_src_hlm_dependencies,
)
from hlm.core.commands.trading import TradingCommand, command_may_exchange_write
from hlm.core.models.session import TradingSessionView
from hlm.core.state_machine.facade import TradingStateMachineFacade

_REPO = Path(__file__).resolve().parents[2]
_RESEARCH = _REPO / "dashboard" / "research_charts"
_PKG = _REPO / "src" / "hlm"


def test_src_hlm_has_no_dependency_violations() -> None:
    violations = validate_src_hlm_dependencies(_PKG)
    assert violations == [], violations


def test_legacy_mutual_import_baseline_unchanged() -> None:
    if not _RESEARCH.is_dir():
        pytest.skip("research_charts missing")
    current = scan_legacy_mutual_imports(_RESEARCH)
    baseline = load_legacy_mutual_import_baseline()
    new_pairs = sorted(set(current) - set(baseline))
    removed_pairs = sorted(set(baseline) - set(current))
    assert not new_pairs, f"new legacy mutual imports: {new_pairs[:10]}"
    # Phase 1a allows improvements (fewer cycles) but records if baseline shrinks
    if removed_pairs:
        pytest.xfail(f"legacy baseline improved (removed pairs): {len(removed_pairs)}")


def test_persistence_writer_inventory_stable() -> None:
    baseline = set(load_persistence_writers_baseline())
    assert "dashboard/research_charts/hlm_live_real_store_v1.py" in baseline
    assert "dashboard/research_charts/hlm_live_preview_sync_v1.py" in baseline


def test_readonly_session_input_not_mutated() -> None:
    path = (
        _REPO
        / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG21_CANONICAL_HISTORICAL_RETIREMENT_20261212/pre_recovery/state/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
    )
    if not path.is_file():
        pytest.skip("fixture missing")
    raw = json.loads(path.read_text(encoding="utf-8"))
    before = copy.deepcopy(raw)
    view = TradingSessionView.from_mapping(raw)
    TradingStateMachineFacade().build_snapshot(view, open_orders=[])
    assert raw == before


def test_state_machine_facade_has_no_exchange_write_imports() -> None:
    facade_py = _PKG / "core" / "state_machine" / "facade.py"
    text = facade_py.read_text(encoding="utf-8")
    assert "hlm_live_real_execution_v1" not in text
    assert "canonical_order_manager" not in text
    assert "save_real_session" not in text


def test_exchange_write_command_classification() -> None:
    assert command_may_exchange_write(TradingCommand.HEDGE_OPEN_50)
    assert not command_may_exchange_write(TradingCommand.WAIT)


def test_models_layer_no_legacy_imports() -> None:
    models_dir = _PKG / "core" / "models"
    for path in models_dir.glob("*.py"):
        if path.name == "__init__.py":
            continue
        assert "research_charts" not in path.read_text(encoding="utf-8")