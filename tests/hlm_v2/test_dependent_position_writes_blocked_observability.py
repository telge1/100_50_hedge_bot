"""Observability for dependent_position_writes_blocked boundary."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from hlm.observability import ComponentId, configure_observability, shutdown_observability
from hlm.observability.config import load_observability_config
from hlm.reconciliation import post_fill_reconcile as post_fill_module
from hlm.reconciliation.post_fill_reconcile import (
    STATUS_PENDING,
    dependent_position_writes_blocked,
    reconcile_after_worker_fills,
)

_DEV_WORKTREE_MARK = "hlm-modular-v2-dev"


def test_post_fill_reconcile_module_resolves_to_v2_worktree() -> None:
    assert _DEV_WORKTREE_MARK in Path(post_fill_module.__file__).resolve().as_posix()
    assert "post_fill_rest_ledger_mismatch" in Path(post_fill_module.__file__).read_text(encoding="utf-8")


@pytest.fixture
def observability_isolated_env(tmp_path, monkeypatch):
    from hlm.positions.confirmed_runtime import clear_position_authority_store
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path / "obs-reconcile")
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def test_dependent_position_writes_blocked_emits_reconciliation_log(tmp_path, monkeypatch) -> None:
    import time

    log_root = tmp_path / "obs"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(log_root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    configure_observability(force=True)
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-tg25-int-short-live",
        "primary_side": "short",
        "trade_generation": 26,
        "state_revision": 3,
        "confirmed_position_snapshot": {
            "status": STATUS_PENDING,
            "trade_generation": 26,
            "reconciliation_blockers": ["rest_lag"],
        },
    }
    assert dependent_position_writes_blocked(
        session,
        caller="unit_test",
        blocked_action="partial_tp",
    )
    shutdown_observability()
    time.sleep(0.15)
    recon_path = load_observability_config().log_path_for(ComponentId.RECONCILIATION)
    main_path = load_observability_config().log_path_for(ComponentId.GLOBAL)
    assert recon_path.is_file(), "expected reconciliation component log"
    text = recon_path.read_text(encoding="utf-8")
    assert "dependent_position_writes_blocked" in text
    assert "position_reconciliation_pending" in text
    assert "DOGEUSDT" in text
    assert main_path.is_file(), "expected main aggregate log to receive hlm.* records"
    main_text = main_path.read_text(encoding="utf-8")
    assert "dependent_position_writes_blocked" in main_text


def test_post_fill_rest_ledger_mismatch_emits_reconciliation_and_main_logs(
    tmp_path, monkeypatch, observability_isolated_env
) -> None:
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

    log_root = tmp_path / "obs-mismatch"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(log_root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    configure_observability(force=True)

    sym = "DOGEUSDT"
    setup = "hlm-obs-mismatch-probe"
    live_sid = f"{setup}-live"
    ledger = HlmAccountingState(
        hedge_setup_id=setup,
        symbol=sym,
        original_main_position_qty=None,
        long_qty=Decimal("250"),
        long_avg=Decimal("0.1"),
        short_qty=Decimal("500"),
        short_avg=Decimal("0.11"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="obs-mismatch-rev",
        data_source="worker_test",
        accounting_status="ok",
    )
    session = {
        "symbol": sym,
        "live_setup_id": live_sid,
        "primary_side": "short",
        "trade_generation": 26,
        "state_revision": 1,
    }
    executor = MagicMock()

    def _flat_reconcile(**kwargs):
        return {
            "ok": True,
            "positions": [
                {"positionIdx": 1, "size": "0", "side": ""},
                {"positionIdx": 2, "size": "0", "side": ""},
            ],
        }

    executor.reconcile_positions = MagicMock(side_effect=_flat_reconcile)
    out = reconcile_after_worker_fills(
        symbol=sym,
        live_setup_id=live_sid,
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=["mismatch-obs-1"],
        executor=executor,
        max_attempts=1,
    )
    assert out.get("blocked") is True
    assert out.get("reason") == "rest_ledger_qty_mismatch"

    shutdown_observability()
    time.sleep(0.2)

    recon_path = load_observability_config().log_path_for(ComponentId.RECONCILIATION)
    main_path = load_observability_config().log_path_for(ComponentId.GLOBAL)
    recon_text = recon_path.read_text(encoding="utf-8")
    main_text = main_path.read_text(encoding="utf-8")

    mismatch_lines = [
        json.loads(line)
        for line in recon_text.splitlines()
        if line.strip() and "post_fill_rest_ledger_mismatch" in line
    ]
    assert mismatch_lines, "expected post_fill_rest_ledger_mismatch in reconciliation.log"
    evt = mismatch_lines[0]
    assert evt["event_name"] == "post_fill_rest_ledger_mismatch"
    assert evt["decision"] == "block"
    inputs = evt["inputs"]
    assert inputs["rest_long"] == "0"
    assert inputs["rest_short"] == "0"
    assert inputs["ledger_long"] == "250"
    assert inputs["ledger_short"] == "500"
    assert inputs["trade_generation"] == 26
    assert inputs["setup_id"] == setup
    assert inputs["primary_side"] == "short"
    assert inputs["mismatch_reason"] == "rest_ledger_qty_mismatch"

    assert "post_fill_rest_ledger_mismatch" in main_text