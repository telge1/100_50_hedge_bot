"""P1HE-GE — coordination sync, atomic terminal session, amend hot path."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


def test_entry_coordination_revision_changes_with_generation():
    from research_charts.hlm_live_entry_coordination_v1 import (
        build_entry_coordination_state,
        entry_coordination_revision,
    )
    from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

    s1 = {
        "entry_order_link_generation": 5,
        "entry_submit_status": "UNKNOWN_RECONCILIATION_REQUIRED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "a", "order_link_id": "l:g5"}},
        "updated_at": "t1",
    }
    s2 = dict(s1)
    s2["entry_order_link_generation"] = 6
    assert entry_coordination_revision(s1) != entry_coordination_revision(s2)
    c = build_entry_coordination_state(s1)
    assert c["pending_entry_session_active"] is True
    assert c["entry_order_link_generation"] == 5


def test_atomic_terminal_release_clears_order_map(tmp_path, monkeypatch):
    from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from research_charts.hlm_live_entry_terminal_reconcile_v1 import atomic_release_mapped_entry
    from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active

    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    session: dict[str, Any] = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-test-live",
        "entry_submit_status": "UNKNOWN_RECONCILIATION_REQUIRED",
        "entry_order_link_generation": 5,
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "oid-5",
                "order_link_id": "h:bb:g5",
                "confirmed_limit_price": "0.05402",
            }
        },
    }
    mapping = dict(session["order_map"][LIVE_ENTRY_REF])
    atomic_release_mapped_entry(
        session,
        preview=None,
        outcome="cancelled_no_fill",
        meta={"order_id": "oid-5", "order_link_id": "h:bb:g5", "price": "0.05402", "cancel_type": "CancelByUser"},
        mapping=mapping,
        persist_preview=False,
        preview_root=None,
        exec_root=tmp_path,
    )
    assert session["order_map"].get(LIVE_ENTRY_REF) is None
    assert session["entry_submit_status"] == "ENTRY_TERMINAL_CANCELLED"
    assert pending_entry_session_active(session) is False
    assert int(session["entry_order_link_generation"]) == 6
    path = tmp_path / "DOGEUSDT_hlm-dogeusdt-test-live_real_exec.json"
    assert path.is_file()
    disk = json.loads(path.read_text())
    assert disk["order_map"] == {}


def test_pending_pre_amend_interactive_fail_fast_no_full_reconcile():
    from research_charts.hlm_live_pending_entry_v1 import pending_entry_pre_amend_reconcile

    doc = {
        "entry_submit_status": "UNKNOWN_RECONCILIATION_REQUIRED",
        "order_map": {"live-entry": {"order_id": "x", "order_link_id": "h:x:g1"}},
    }
    out = pending_entry_pre_amend_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-test-live",
        doc=doc,
        open_orders=[],
        interactive_amend=True,
    )
    assert out.get("needs_full_reconcile") is not True
    assert out.get("needs_lifecycle_reconcile") is True
    assert out.get("reason") == "no_open_entry_order_on_exchange"


def test_patch_preview_limit_price_after_amend():
    from research_charts.hlm_live_order_prepare_v1 import patch_preview_limit_price_after_amend

    preview = {
        "strategy": {"planned_long_qty": "200", "entry_type": "Limit", "limit_price": "0.05"},
        "revision": 3,
        "action_lines": [{"live_line_ref": "live-entry", "hedge_action": "main_long_open", "limit_price": "0.05"}],
    }
    out = patch_preview_limit_price_after_amend(preview, limit_price="0.051")
    assert out["ok"] is True
    assert preview["strategy"]["limit_price"] == "0.051"
    assert preview["revision"] == 4