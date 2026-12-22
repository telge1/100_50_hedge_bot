"""TG44 trace-anchored replay — Phase 0/1 (evidence + milestone MVP, isolated).

Determinism: HLM_COOPERATIVE_YIELD_ENABLED=0 and HLM_WS_FAST_EXECUTION_ENABLED=0 for this module.
Production-parity wake/yield replay is a later phase (explicitly not claimed here).

Oracles:
  IST  — oracle_ist_observed_e6848ed0.json (reproduce live defects on baseline)
  SOLL — oracle_soll_regression_contract.json (target after approved fixes)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_FILLED
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import get_engine
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_live_terminal_order_chart_v1 import partial_tp_drawing_retired
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.tests import hlm_tg44_replay_fixtures_v1 as tg44

pytestmark = pytest.mark.usefixtures("tg44_replay_env")


@pytest.fixture
def tg44_replay_env(tmp_path, monkeypatch):
    """Isolated tmp user_data — never reads production user_data at test runtime."""
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "tg44_replay")
    monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "0")
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    yield {"iso": iso, "tmp": tmp_path}


def test_phase0_evidence_manifest_present_and_trace_counts():
    m = tg44.load_manifest()
    assert m["baseline_functional_sha"].startswith("e6848ed0")
    assert m["trade_generation"] == tg44.TRADE_GENERATION
    assert m["artifacts"]["tg44_execution_trace_full.jsonl"]["count"] >= 5000
    assert m["artifacts"]["ws_execution_ingress_unique_rows"] == 6
    assert m["artifacts"]["trace_supplement_count"] >= 1
    assert (tg44.evidence_dir() / "tg44_ws_replay_messages.json").is_file()
    assert (tg44.evidence_dir() / "oracle_ist_observed_e6848ed0.json").is_file()


def test_phase0_ist_observed_ledger_not_source_of_ws_ingress():
    """WS ingress count must exceed observed ledger fill count (terminal fills in trace only)."""
    ist = tg44.load_ist_oracle()
    ledger = tg44.milestone_ledger_observed()
    assert ist["ledger_fill_count"] == len(ledger.get("fills") or [])
    ws_msgs = tg44.load_ws_replay_messages()
    assert len(ws_msgs) > ist["ledger_fill_count"]
    assert ist["terminal_fills_booked_in_ledger"] is False


def test_phase0_unverified_duplicate_exec_id_documented():
    m = tg44.load_manifest()
    kinds = {u.get("kind") for u in m.get("unverified") or []}
    assert "UNVERIFIED_DUPLICATE_EXEC_ID_CONFLICT" in kinds


def test_phase0_accounting_apply_oracle_three_applies():
    rows = tg44.load_accounting_apply_oracle()
    assert len(rows) == 3
    exec_ids = {r["payload"]["exec_id"] for r in rows}
    assert exec_ids == {
        "df5bcab2-c63c-593c-b223-57717d2c3a3d",
        "e0d90222-8a18-52cb-a26f-b328babad492",
        "e0f07eb2-0372-574b-94ae-0032293ed803",
    }


def _seed_replay_session_and_preview(iso: dict) -> None:
    preview = tg44.milestone_preview_slim()
    exec_root = iso["ud"] / "hlm_live_real_exec_v1"
    prev_root = iso["ud"] / "hlm_live_preview_v1"
    prev_root.mkdir(parents=True, exist_ok=True)
    exec_root.mkdir(parents=True, exist_ok=True)
    preview["symbol"] = tg44.SYM
    preview["live_setup_id"] = tg44.LIVE_SETUP_ID
    save_preview(preview, root=prev_root)
    session = {
        "symbol": tg44.SYM,
        "live_setup_id": tg44.LIVE_SETUP_ID,
        "trade_generation": tg44.TRADE_GENERATION,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": 22,
        "primary_side": "long",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "ce5d4145-4bc6-4c35-bb7c-1eb7401d7f04",
                "order_link_id": "h:bb600d70:ff7b7cab:g22",
                "hedge_action": "main_long_open",
            },
            "ll-e7a1c3209566": {
                "order_id": "13b379a2-2312-4c1a-bbfd-1ec96188c3c4",
                "order_link_id": "h:bb600d70:f21f3c1e:g44",
                "hedge_action": "hedge_open_50",
            },
            "ll-a2030afcf51e": {
                "order_id": "75155d36-f259-441f-a70b-3e1ba7b41589",
                "order_link_id": "",
                "hedge_action": "hedge_close_25",
            },
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_OPEN_SUBMITTED"},
    }
    save_real_session(session, root=exec_root)


def test_phase1_milestone_worker_replay_hedge_fill_from_exchange_evidence(tg44_replay_env):
    """Productive worker path: one TG44 hedge WS ingress (evidence) applies to isolated ledger."""
    iso = tg44_replay_env["iso"]
    _seed_replay_session_and_preview(iso)
    engine = get_engine(symbol=tg44.SYM, setup_id=tg44.LIVE_SETUP_ID)
    msgs = tg44.load_ws_replay_messages()
    hedge = next(m for m in msgs if m["fast"]["data"][0].get("execId") == "e0d90222-8a18-52cb-a26f-b328babad492")
    t0 = time.perf_counter()
    fast, full = tg44.ws_messages_from_replay_item(hedge)
    hres = engine.ingest_ws_message(fast) + engine.ingest_ws_message(full)
    replay_ms = (time.perf_counter() - t0) * 1000.0
    st = engine.ensure_setup(tg44.SYM, tg44.HEDGE_SETUP_ID)
    assert any(r.get("applied") == "applied" for r in hres)
    assert len(st.fills) == 1
    assert st.fills[0].execution_id == "e0d90222-8a18-52cb-a26f-b328babad492"
    assert replay_ms < 30_000


def test_phase1_milestone_accounting_apply_oracle_matches_live_ist_not_replay_engine():
    """Live IST accounting path (trace oracle) — full 3-step worker replay deferred to Phase 2 driver."""
    oracle = tg44.load_accounting_apply_oracle()
    assert len(oracle) == 3
    assert oracle[-1]["payload"]["ledger_after"]["short_qty"] == "125"


def test_phase1_milestone_terminal_ingress_does_not_match_ist_ledger_count(tg44_replay_env):
    """Inject terminal WS evidence after core fills — IST: still missing terminal bookings (SOLL: more fills)."""
    iso = tg44_replay_env["iso"]
    _seed_replay_session_and_preview(iso)
    engine = get_engine(symbol=tg44.SYM, setup_id=tg44.LIVE_SETUP_ID)

    msgs = tg44.load_ws_replay_messages()
    for item in msgs:
        fast, full = tg44.ws_messages_from_replay_item(item)
        engine.ingest_ws_message(fast)
        engine.ingest_ws_message(full)

    st = engine.ensure_setup(tg44.SYM, tg44.HEDGE_SETUP_ID)
    ist = tg44.load_ist_oracle()
    soll = tg44.load_soll_contract()
    observed_ledger = tg44.milestone_ledger_observed()

    assert len(msgs) == 6
    assert len(st.fills) < len(msgs), "not all exchange ingress rows become worker fills in replay"
    assert len(observed_ledger.get("fills") or []) == ist["ledger_fill_count"]
    assert ist["terminal_fills_booked_in_ledger"] is False
    assert len(observed_ledger.get("fills") or []) < len(msgs)
    assert soll["ledger_includes_all_owned_terminal_fills"] is True


def test_phase1_ist_partial_retirement_live_vs_backend_helper():
    """Live IST (TG44-05): overlay visible after fill — not reproduced by partial_tp_drawing_retired alone."""
    sess = tg44.milestone_session_pre_flat()
    preview = tg44.milestone_preview_slim()
    lc = sess.get("hedge_lifecycle_p1hfg") or {}
    assert lc.get("tp_state") == TP_FILLED
    assert lc.get("hedge_state") == HEDGE_FILLED
    meta = {"hedge_action": "hedge_close_25", "owner": "HLM_SIM"}
    retired = partial_tp_drawing_retired(sess, meta=meta, preview=preview)
    ist = tg44.load_ist_oracle()
    soll = tg44.load_soll_contract()
    assert ist["partial_overlay_retirement_live"] is False
    assert soll["partial_tp_drawing_retired_after_fill"] is True
    # Backend helper on frozen milestone does not capture live chart/overlay IST — Phase 4 browser.
    assert retired is True


def test_phase1_ist_accounting_recovery_pending_terminal_session_milestone():
    sess = tg44.load_json("milestone_session_terminal_disk.json")
    pending = session_accounting_recovery_pending(sess)
    ist = tg44.load_ist_oracle()
    assert pending is True
    assert pending == ist["accounting_recovery_pending_post_flat"]


def test_phase1_amend_confirm_failed_in_order_lifecycle_evidence():
    events = tg44.load_json("tg44_order_lifecycle_events.json")
    failed = [e for e in events if e.get("event_type") == "order_amend_confirm_failed"]
    assert len(failed) >= 1
    assert failed[0]["payload"].get("order_id", "").startswith("75155d36")


def test_phase1_oracle_soll_vs_ist_not_conflated():
    ist = tg44.load_ist_oracle()
    soll = tg44.load_soll_contract()
    assert ist["ledger_residual_at_flat_preflat"] != soll["ledger_flat_residual"]
    assert ist["partial_overlay_retirement_live"] is not soll["partial_tp_drawing_retired_after_fill"]


def test_phase1_performance_reference_is_live_only_not_replay():
    m = tg44.load_manifest()
    perf = m.get("performance_reference_live_only") or {}
    assert perf.get("note") and "not replay" in str(perf.get("note")).lower()
    assert perf.get("stage_lock_hold_ms_max") == 22330.86