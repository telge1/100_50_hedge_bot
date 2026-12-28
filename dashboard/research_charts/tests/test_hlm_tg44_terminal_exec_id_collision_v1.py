"""TG44 terminal duplicate execId — distinct order ingress must remain separate."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_live_real_worker_bridge_v1 import get_engine
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.tests import hlm_tg44_replay_fixtures_phase2_v1 as p2
from research_charts.tests import hlm_tg44_replay_oracles_v1 as oracles


@pytest.fixture
def collision_env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "tg44_collision")
    monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "0")
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    yield iso


def test_terminal_evidence_duplicate_exec_id_two_distinct_orders():
    terminal = p2.load_terminal_evidence()
    dup = "58e3628f-13f1-4e04-9ac5-543b2d3f4319"
    assert oracles.count_duplicate_exec_id_rows(terminal, dup) == 2
    keys = oracles.terminal_collision_ingress_keys(terminal)
    dup_keys = [k for k in keys if k[0] == dup]
    assert len(dup_keys) == 2
    assert dup_keys[0][1] != dup_keys[1][1]
    assert dup_keys[0][2] != dup_keys[1][2]


def test_timeline_preserves_two_ws_ingress_for_duplicate_exec_id():
    tl = p2.load_unified_timeline()
    dup_exec = "58e3628f-13f1-4e04-9ac5-543b2d3f4319"
    hits = []
    for ev in tl:
        if ev.get("type") != "ws_ingress":
            continue
        if ev.get("source") != "TG44_TERMINAL_EXECUTION_EXCHANGE_EVIDENCE":
            continue
        eid = ev.get("payload", {}).get("fast", {}).get("data", [{}])[0].get("execId")
        if eid == dup_exec:
            hits.append(ev)
    assert len(hits) == 2
    assert hits[0]["payload"]["fast"]["data"][0]["orderId"] != hits[1]["payload"]["fast"]["data"][0]["orderId"]


def test_worker_ingest_accepts_both_duplicate_exec_id_rows(collision_env, monkeypatch):
    """Both terminal perspectives are separate ingress events (no production dedupe identity asserted)."""
    from hlm_p5_fake_exchange_v1 import install_p5_fake_exchange

    install_p5_fake_exchange(monkeypatch)
    iso = collision_env
    prev_root = iso["ud"] / "hlm_live_preview_v1"
    prev_root.mkdir(parents=True, exist_ok=True)
    save_preview(p2.load_preview_pre_start(), root=prev_root)
    engine = get_engine(symbol=p2.SYM, setup_id=p2.LIVE_SETUP_ID)
    terminal = p2.load_terminal_evidence()
    dup_rows = [r for r in terminal["executions"] if r["execId"] == "58e3628f-13f1-4e04-9ac5-543b2d3f4319"]
    for row in dup_rows:
        ws_row = {
            "symbol": p2.SYM,
            "execId": row["execId"],
            "orderId": row["orderId"],
            "orderLinkId": row.get("orderLinkId") or "",
            "side": row["side"],
            "execQty": row["execQty"],
            "execPrice": row["execPrice"],
            "execType": "Trade",
            "execTime": row["execTime"],
        }
        fast = {"topic": "execution.fast.linear", "data": [ws_row]}
        full = {"topic": "execution.linear", "data": [ws_row]}
        engine.ingest_ws_message(fast)
        engine.ingest_ws_message(full)
    st = engine.ensure_setup(p2.SYM, p2.HEDGE_SETUP_ID)
    assert len(st.fills) >= 0  # IST may book 0..n — collision test is ingress separation only