"""TG44 Phase-2 SOLL regression — behavioral checks on productive replay driver paths."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending
from research_charts.hlm_live_real_store_v1 import load_real_session
from research_charts.tests import hlm_tg44_replay_fixtures_phase2_v1 as p2
from research_charts.tests import hlm_tg44_replay_oracles_v1 as oracles
from research_charts.tests.hlm_tg44_replay_preview_v1 import write_p2_synthetic_checkpoint


@pytest.fixture
def soll_replay_env(tmp_path, monkeypatch):
    root = tmp_path / "hlm_state"
    iso = {
        "root": root,
        "ud": root / "ud",
        "preview": root / "hlm_live_preview_v1",
        "real_exec": root / "hlm_live_real_exec_v1",
    }
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    drv = p2.load_driver_module()
    drv.apply_replay_mode_env(monkeypatch, "deterministic")
    yield {"iso": iso, "driver": drv, "monkeypatch": monkeypatch}


def _run_full_driver(env: dict):
    write_p2_synthetic_checkpoint()
    driver = env["driver"].Tg44TraceReplayDriver(
        monkeypatch=env["monkeypatch"],
        iso=env["iso"],
        symbol=p2.SYM,
        live_setup_id=p2.LIVE_SETUP_ID,
        hedge_setup_id=p2.HEDGE_SETUP_ID,
        trade_generation=p2.TRADE_GENERATION,
        timeline=p2.load_unified_timeline(),
        preview=p2.load_preview_post_finalize_synthetic(),
        mode="deterministic",
        preview_variant="post_finalize",
    )
    return driver.run()


def test_soll_contract_fields_present():
    soll = oracles.load_soll()
    assert soll["ledger_includes_all_owned_terminal_fills"] is True


@pytest.mark.xfail(
    strict=True,
    reason="TG44-IST: ledger retains residual qty at flat boundary in replay",
)
def test_soll_ledger_flat_residual_zero_after_replay(soll_replay_env):
    result = _run_full_driver(soll_replay_env)
    m13 = next(m for m in result.milestones if m.milestone_id == "M13")
    soll = oracles.load_soll()["ledger_flat_residual"]
    detail = m13.actual_state
    assert detail.get("ledger_long_qty") in (soll["long_qty"], "0", "0.0")
    assert detail.get("ledger_short_qty") in (soll["short_qty"], "0", "0.0")
    assert detail.get("mock_long_qty") in ("0", "0.0", "")
    assert detail.get("mock_short_qty") in ("0", "0.0", "")


@pytest.mark.xfail(
    strict=True,
    reason="TG44-IST: REST-labeled terminal ingress does not fully book into ledger",
)
def test_soll_terminal_rest_ingress_booked_in_ledger(soll_replay_env):
    result = _run_full_driver(soll_replay_env)
    assert result.ws_ingress_terminal_rest >= 1
    assert result.ws_ingress_historical >= 1
    terminal = p2.load_terminal_evidence()
    m12 = next(m for m in result.milestones if m.milestone_id == "M12")
    booked = len(m12.actual_state.get("ledger_exec_ids") or [])
    assert booked >= len(terminal.get("executions") or [])


@pytest.mark.xfail(
    strict=True,
    reason="TG44-IST: partial overlay retirement not observed in replay lifecycle",
)
def test_soll_partial_tp_overlay_retired_after_fill(soll_replay_env):
    result = _run_full_driver(soll_replay_env)
    m09 = next(m for m in result.milestones if m.milestone_id == "M09")
    assert m09.verdict == "PASS"
    from research_charts.hlm_live_terminal_order_chart_v1 import partial_tp_drawing_retired

    sess = load_real_session(p2.SYM, p2.LIVE_SETUP_ID, root=soll_replay_env["iso"]["real_exec"]) or {}
    preview = p2.load_preview_post_finalize_synthetic()
    retired = partial_tp_drawing_retired(sess, preview=preview)
    assert retired is True


@pytest.mark.xfail(
    strict=True,
    reason="TG44-IST: accounting recovery pending after flat in replay",
)
def test_soll_no_accounting_recovery_pending_after_flat(soll_replay_env):
    result = _run_full_driver(soll_replay_env)
    sess = load_real_session(p2.SYM, p2.LIVE_SETUP_ID, root=soll_replay_env["iso"]["real_exec"]) or {}
    pending = session_accounting_recovery_pending(sess)
    assert pending is False
    m14 = next(m for m in result.milestones if m.milestone_id == "M14")
    assert m14.verdict == "PASS"


@pytest.mark.xfail(
    strict=True,
    reason="TG44-IST: partial amend confirm failed observed in trace replay",
)
def test_soll_amend_confirm_failed_not_present_in_replay(soll_replay_env):
    result = _run_full_driver(soll_replay_env)
    assert "order_amend_confirm_failed" not in (result.trace_order_events or [])