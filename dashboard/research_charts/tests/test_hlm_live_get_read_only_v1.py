"""live_get (finalize=light) must not persist preview documents."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from research_charts.hlm_live_preview_sync_v1 import apply_prepare_strategy_to_preview
from research_charts.hlm_live_service_v1 import live_get, live_prepare
from research_charts.hlm_live_store_v1 import load_preview, preview_path, save_preview
from research_charts.hlm_manual_sim_lab_v1 import SimLabBundle, save_bundle
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests


def _hedge_hline(ws, sym: str, price: float = 0.045) -> str:
    d = ws._trp["make_hline"](symbol=sym, price=price, created_on_timeframe="5m")
    meta = {
        "hedge_schema_version": 1,
        "hedge_setup_id": "hlm-doge-ro",
        "hedge_action": "hedge_open_50",
        "trigger_direction": "down",
        "owner": "HLM_SIM",
    }
    ws.drawings.add_drawing(d)
    updated = ws._trp["dc_replace"](d, metadata=meta)
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()
    return str(updated.drawing_id)


@pytest.fixture
def ro_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    ws = reset_workspace_for_tests()
    sym, sid = "DOGEUSDT", "hlm-doge-ro-live"
    root = iso["preview"]
    return {"ws": ws, "sym": sym, "sid": sid, "root": root}


def test_live_get_light_existing_preview_no_persistence(ro_env):
    sym, sid, root = ro_env["sym"], ro_env["sid"], ro_env["root"]
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": "hlm-doge-ro",
        "preview_id": "prev-ro-1",
        "revision": 3,
        "strategy": {"entry_type": "Limit", "planned_long_qty": "400"},
        "action_lines": [],
    }
    save_preview(preview, root=root)
    path = preview_path(sym, sid, root=root)
    before = path.read_text(encoding="utf-8")
    out = live_get(
        {"symbol": sym, "hedge_setup_id": "hlm-doge-ro", "finalize": "light"},
        session=ro_env["ws"],
    )
    assert out["ok"] is True
    assert out["preview"]["revision"] == 3
    after = path.read_text(encoding="utf-8")
    assert before == after


def test_live_get_light_missing_preview_no_bootstrap(ro_env):
    ws, sym, sid, root = ro_env["ws"], ro_env["sym"], ro_env["sid"], ro_env["root"]
    _hedge_hline(ws, sym)
    path = preview_path(sym, sid, root=root)
    assert not path.is_file()
    out = live_get({"symbol": sym, "finalize": "light"}, session=ws)
    assert out["ok"] is True
    assert out["preview"] is None
    assert "no_preview" in (out.get("validation") or {}).get("reasons", [])
    assert not path.is_file()


def test_limit_backfill_via_apply_prepare_with_strategy_change(ro_env, monkeypatch):
    sym, sid, root = ro_env["sym"], ro_env["sid"], ro_env["root"]
    bundle = SimLabBundle(
        symbol=sym,
        hedge_setup_id="hlm-doge-ro",
        sim_setup_id="hlm-doge-ro-manual-sim",
        pending_entry={
            "status": "PREPARED_SIM",
            "order_type": "Limit",
            "qty": "400",
            "limit_price": "0.04591",
        },
    )
    save_bundle(bundle)
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": "hlm-doge-ro",
        "preview_id": "prev-ro-limit",
        "revision": 5,
        "strategy": {"entry_type": "Limit", "planned_long_qty": "300"},
        "action_lines": [],
    }
    save_preview(preview, root=root)
    body = {"symbol": sym, "planned_long_qty": "500", "entry_type": "Limit"}
    doc = deepcopy(preview)
    changed = apply_prepare_strategy_to_preview(doc, body, session=ro_env["ws"])
    assert changed is True
    assert doc["strategy"]["planned_long_qty"] == "500"
    assert doc["strategy"]["limit_price"] == "0.04591"
    assert doc["revision"] == 6


@pytest.mark.parametrize("primary_side", ["LONG_PRIMARY", "SHORT_PRIMARY"])
def test_limit_backfill_respects_primary_side(ro_env, primary_side):
    sym, sid, root = ro_env["sym"], ro_env["sid"], ro_env["root"]
    bundle = SimLabBundle(
        symbol=sym,
        hedge_setup_id="hlm-doge-ro",
        sim_setup_id="hlm-doge-ro-manual-sim",
        pending_entry={
            "status": "PREPARED_SIM",
            "order_type": "Limit",
            "qty": "400",
            "limit_price": "0.04555",
        },
    )
    save_bundle(bundle)
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": "hlm-doge-ro",
        "preview_id": f"prev-{primary_side}",
        "revision": 1,
        "primary_side": primary_side,
        "strategy": {"entry_type": "Limit", "planned_long_qty": "400"},
        "action_lines": [],
    }
    doc = deepcopy(preview)
    changed = apply_prepare_strategy_to_preview(
        doc, {"symbol": sym, "entry_type": "Limit", "planned_long_qty": "400"}, session=ro_env["ws"]
    )
    assert changed is True
    assert doc["strategy"]["limit_price"] == "0.04555"
    assert doc.get("primary_side") == primary_side


def test_limit_backfill_via_live_prepare_single_revision_bump(ro_env):
    sym, sid, root = ro_env["sym"], ro_env["sid"], ro_env["root"]
    bundle = SimLabBundle(
        symbol=sym,
        hedge_setup_id="hlm-doge-ro",
        sim_setup_id="hlm-doge-ro-manual-sim",
        pending_entry={
            "status": "PREPARED_SIM",
            "order_type": "Limit",
            "qty": "400",
            "limit_price": "0.04610",
        },
    )
    save_bundle(bundle)
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": "hlm-doge-ro",
        "preview_id": "prev-ro-prep",
        "revision": 2,
        "strategy": {"entry_type": "Limit", "planned_long_qty": "400"},
        "action_lines": [],
    }
    save_preview(preview, root=root)
    live_prepare(
        ro_env["ws"],
        {
            "symbol": sym,
            "hedge_setup_id": "hlm-doge-ro",
            "entry_type": "Limit",
            "planned_long_qty": "400",
        },
    )
    loaded = load_preview(sym, sid, root=root)
    assert loaded is not None
    assert loaded["strategy"].get("limit_price") == "0.04610"
    assert int(loaded["revision"]) == 3