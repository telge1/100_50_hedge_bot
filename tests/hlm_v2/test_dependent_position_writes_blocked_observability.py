"""Observability for dependent_position_writes_blocked boundary."""

from __future__ import annotations

import json
from pathlib import Path

from hlm.observability import ComponentId, configure_observability, shutdown_observability
from hlm.observability.config import load_observability_config
from hlm.reconciliation.post_fill_reconcile import STATUS_PENDING, dependent_position_writes_blocked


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