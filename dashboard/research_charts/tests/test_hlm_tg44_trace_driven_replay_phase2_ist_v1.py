"""TG44 Phase-2 trace-driven replay — IST observations (baseline defects allowed)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_live_real_store_v1 import load_real_session
from research_charts.hlm_live_service_v1 import live_start, validate_preview_doc
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.tests import hlm_tg44_replay_fixtures_phase2_v1 as p2
from research_charts.tests import hlm_tg44_replay_oracles_v1 as oracles
from research_charts.tests.hlm_tg44_replay_preview_v1 import (
    build_post_finalize_synthetic_preview,
    load_stale_pre_start_preview,
    write_p2_synthetic_checkpoint,
)


def _iso_from_conftest_root(tmp_path: Path) -> dict:
    """Paths from conftest autouse `apply_hlm_test_isolation(tmp_path / 'hlm_state')`."""
    root = tmp_path / "hlm_state"
    return {
        "root": root,
        "ud": root / "ud",
        "preview": root / "hlm_live_preview_v1",
        "real_exec": root / "hlm_live_real_exec_v1",
        "audit": root / "hlm_live_real_audit_v1",
        "sim": root / "hlm_sim_prod_v1",
    }


@pytest.fixture(params=["deterministic", "production_parity"])
def tg44_phase2_env(tmp_path, monkeypatch, request):
    iso = _iso_from_conftest_root(tmp_path)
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
    driver = p2.load_driver_module()
    driver.apply_replay_mode_env(monkeypatch, request.param)
    export_dir = tmp_path / "milestone_exports" / request.param
    yield {"iso": iso, "mode": request.param, "export_dir": export_dir, "driver": driver, "monkeypatch": monkeypatch}


def test_phase2_synthetic_preview_validates_ready_for_start(tg44_phase2_env):
    from research_charts.hlm_live_store_v1 import load_preview, save_preview
    from research_charts.hlm_live_service_v1 import validate_preview_doc

    env = tg44_phase2_env
    preview = build_post_finalize_synthetic_preview()
    save_preview(preview, root=env["iso"]["preview"])
    loaded = load_preview(p2.SYM, p2.LIVE_SETUP_ID, root=env["iso"]["preview"])
    assert len(loaded.get("action_lines") or []) >= 3
    v = validate_preview_doc(loaded)
    assert v.get("hedge_valid") is True, v.get("hedge_reasons")
    assert v.get("ready_for_start") is True, v.get("exchange_blockers")


def test_phase2_checkpoint_manifest_and_timeline():
    write_p2_synthetic_checkpoint()
    m = p2.load_manifest()
    assert m["trade_generation"] == 44
    tl = p2.load_unified_timeline()
    assert len(tl) >= 20


def test_phase2_start_negative_stale_preview_blocked(tg44_phase2_env):
    from hlm_p5_fake_exchange_v1 import install_p5_fake_exchange
    from research_charts import hlm_setup_registry_v1 as reg_mod

    env = tg44_phase2_env
    install_p5_fake_exchange(env["monkeypatch"])
    reg_mod._save({p2.SYM: p2.HEDGE_SETUP_ID})
    stale = load_stale_pre_start_preview()
    save_preview(stale, root=env["iso"]["preview"])
    assert (stale.get("sync_state") or {}).get("status") == "STALE"
    out = live_start(
        {
            "symbol": p2.SYM,
            "live_setup_id": p2.LIVE_SETUP_ID,
            "user_confirmed_real_start": True,
        }
    )
    assert out.get("blocked") is True
    assert out.get("reason") == "preview_not_ready_for_start"
    v = validate_preview_doc(stale)
    assert v.get("ready_for_start") is False


@pytest.mark.parametrize("tg44_phase2_env", ["deterministic"], indirect=True)
def test_phase2_start_positive_synthetic_preview_activates_session(tg44_phase2_env):
    env = tg44_phase2_env
    drv_mod = env["driver"]
    preview = build_post_finalize_synthetic_preview()
    timeline = [
        {"type": "live_start", "ts_utc": "2026-12-22T11:13:00Z", "source": "test", "payload": {}},
        {
            "type": "milestone",
            "ts_utc": "2026-12-22T11:13:00.500Z",
            "source": "test",
            "payload": {"milestone_id": "M01", "label": "START"},
        },
    ]
    driver = drv_mod.Tg44TraceReplayDriver(
        monkeypatch=env["monkeypatch"],
        iso=env["iso"],
        symbol=p2.SYM,
        live_setup_id=p2.LIVE_SETUP_ID,
        hedge_setup_id=p2.HEDGE_SETUP_ID,
        trade_generation=p2.TRADE_GENERATION,
        timeline=timeline,
        preview=preview,
        mode="deterministic",
        preview_variant="post_finalize",
    )
    result = driver.run()
    assert result.live_start_outcome is not None
    assert result.live_start_outcome.get("blocked") is not True, result.live_start_outcome
    sess = load_real_session(p2.SYM, p2.LIVE_SETUP_ID, root=env["iso"]["real_exec"]) or {}
    assert sess.get("real_session_active") is True
    m01 = next(m for m in result.milestones if m.milestone_id == "M01")
    assert m01.verdict == "PASS"


def test_phase2_full_timeline_driver_ist_lifecycle(tg44_phase2_env):
    env = tg44_phase2_env
    preview = p2.load_preview_post_finalize_synthetic()
    driver = env["driver"].Tg44TraceReplayDriver(
        monkeypatch=env["monkeypatch"],
        iso=env["iso"],
        symbol=p2.SYM,
        live_setup_id=p2.LIVE_SETUP_ID,
        hedge_setup_id=p2.HEDGE_SETUP_ID,
        trade_generation=p2.TRADE_GENERATION,
        timeline=p2.load_unified_timeline(),
        preview=preview,
        mode=env["mode"],
        preview_variant="post_finalize",
        export_dir=env["export_dir"],
    )
    result = driver.run()
    counts = oracles.milestone_verdict_counts(result.milestones)
    assert result.ws_ingress_count >= 6
    assert len(result.milestones) == 14
    m01 = next(m for m in result.milestones if m.milestone_id == "M01")
    m02 = next(m for m in result.milestones if m.milestone_id == "M02")
    assert m01.verdict == "PASS", (m01.notes, m01.actual_state)
    assert m02.verdict in ("PASS", "FAIL", "BLOCKED")
    assert counts["PASS"] + counts["FAIL"] + counts["BLOCKED"] == 14
    m12 = next(m for m in result.milestones if m.milestone_id == "M12")
    assert m12.verdict in ("FAIL", "BLOCKED", "PASS")