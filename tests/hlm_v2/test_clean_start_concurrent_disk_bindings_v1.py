"""QA: flat-reconciled disk label vs concurrent order_map / PA after preflight window."""

from __future__ import annotations

from pathlib import Path

import pytest

from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_clean_start_v1 import (
    assess_automatic_clean_start_before_real_trade,
    persist_automatic_clean_start_session,
)


@pytest.fixture
def clean_start_disk_env(tmp_path, monkeypatch):
    from hlm.persistence.real_session_runtime_ports import install_real_session_runtime_ports
    from hlm.persistence.real_session_store import resolve_real_exec_dir, save_real_session

    root = resolve_real_exec_dir(default_parent=tmp_path)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITE", "1")
    install_real_session_runtime_ports(assert_hlm_state_write_allowed=lambda _p: None)
    return {"root": root, "save": save_real_session}


def test_assess_blocks_owned_orders_despite_flat_rest_after_preflight_race(clean_start_disk_env) -> None:
    """Gate at REAL START must see concurrent bindings even when REST is flat."""
    from decimal import Decimal

    from research_charts.tests.test_hlm_clean_start_stale_position_authority_incident_v1 import LIVE_ENTRY_REF

    sym, sid = "DOGEUSDT", "hlm-doge-concurrent-live"
    sess = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 21,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "live-concurrent-1", "exchange_status": "New"}},
    }
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=sym,
        live_setup_id=sid,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "owned_non_terminal_orders"


def test_qa_flat_reconciled_disk_persist_gap_when_concurrent_bindings_present(clean_start_disk_env) -> None:
    """
    Documents disk-race gap (correction plan required — do not treat as pass).

    See docs/hlm_v2/CLEAN_START_CONCURRENT_DISK_BINDINGS_CORRECTION_PLAN.md
    """
    from hlm.persistence.real_session_store import load_real_session, mutate_real_session

    from research_charts.tests.test_hlm_clean_start_stale_position_authority_incident_v1 import LIVE_ENTRY_REF

    sym, sid = "DOGEUSDT", "hlm-doge-persist-race-live"
    root: Path = clean_start_disk_env["root"]
    clean_start_disk_env["save"](
        {
            "symbol": sym,
            "live_setup_id": sid,
            "trade_generation": 21,
            "state_revision": 5,
            "entry_submit_status": FLAT_RECONCILE_STATUS,
            "order_map": {},
        },
        root=root,
    )

    def _concurrent_binding_race(doc: dict) -> None:
        doc["order_map"] = {
            LIVE_ENTRY_REF: {"order_id": "post-preflight-fill", "exchange_status": "New"},
        }
        doc["confirmed_position_snapshot"] = {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "pending_rest",
            "trade_generation": 21,
        }

    mutate_real_session(sym, sid, _concurrent_binding_race, root=root)

    cleaned = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 22,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "order_map": {},
    }
    persist_automatic_clean_start_session(
        cleaned,
        symbol=sym,
        live_setup_id=sid,
        cleared_fields=["order_map", "confirmed_position_snapshot", "position_authority"],
        root=root,
    )
    doc = load_real_session(sym, sid, root=root)
    assert doc is not None
    assert doc.get("order_map") == {}
    assert int(doc.get("trade_generation") or 0) >= 22