"""P1HFL-F1 — stale P1HFL-D pytest fault signature + production write guard."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_test_isolation_v1 import (  # noqa: E402
    HlmTestProductionWriteForbidden,
    apply_hlm_test_isolation,
    production_user_data_root,
)
from research_charts.hlm_worker_execution_fault_v1 import (  # noqa: E402
    clear_stale_p1hfld_regression_test_fault,
    is_p1hfld_regression_test_fault,
    record_worker_execution_fault,
)
from research_charts.hlm_worker_status_v1 import load_worker_status, save_worker_status, worker_data_dir  # noqa: E402


def test_regression_test_fault_signature_unique():
    assert is_p1hfld_regression_test_fault(
        {
            "stage": "process_p1hfg_tick",
            "error_type": "RuntimeError",
            "message": "boom",
        }
    )
    assert not is_p1hfld_regression_test_fault({"message": "boom", "stage": "autonomous_worker_tick"})


def test_clear_stale_fault_dry_run_and_apply(tmp_path, monkeypatch):
    worker_dir = tmp_path / "hlm_worker"
    worker_dir.mkdir()
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    sid = "hlm-dogeusdt-baee881d-live"
    record_worker_execution_fault(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        stage="process_p1hfg_tick",
        error_type="RuntimeError",
        message="boom",
    )
    dry = clear_stale_p1hfld_regression_test_fault(live_setup_id=sid, dry_run=True)
    assert dry.get("ok") is True
    st = load_worker_status()
    assert (st.get("setup_state") or {}).get(sid, {}).get("hlm_execution_status") == "FAULT"
    out = clear_stale_p1hfld_regression_test_fault(live_setup_id=sid, dry_run=False)
    assert out.get("ok") is True
    st2 = load_worker_status()
    setup = (st2.get("setup_state") or {}).get(sid) or {}
    assert setup.get("execution_fault") is None
    assert setup.get("hlm_execution_status") == "OK"
    assert st2.get("last_execution_fault") is None
    assert st2.get("hlm_execution_status") == "OK"


def test_save_worker_status_blocks_production_under_pytest(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    prod_status = production_user_data_root() / "hlm_worker" / "status.json"
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: prod_status.parent)
    with pytest.raises(HlmTestProductionWriteForbidden):
        save_worker_status({"hlm_execution_status": "OK"})
