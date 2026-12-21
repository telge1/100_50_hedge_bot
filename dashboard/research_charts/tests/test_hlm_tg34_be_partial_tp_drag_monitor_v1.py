"""TG34 — BE override UNSET persist, terminal partial TP display, monitor JSON gate, C dispatch trace."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from hlm.persistence.session_patch import SESSION_PATCH_UNSET
from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_exit_service_v1 import handle_exit_chart_event
from research_charts.hlm_exit_state_v1 import HlmExitLevelState, save_exit_state
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    bind_manual_override_meta,
    build_real_exit_levels,
    clear_manual_overrides_on_confirmed_fill,
    plan_real_dynamic_exit_sync,
)
from research_charts.hlm_live_real_store_v1 import load_real_session, mutate_real_session, persist_real_session_patch, save_real_session
from research_charts.hlm_live_terminal_order_chart_v1 import partial_tp_order_display_active
from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_ref_a
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_BASE = "hlm-tg34"
_LIVE = f"{_BASE}-live"
_MONITOR_SH = (
    Path(__file__).resolve().parents[3]
    / "hedge_line_manager_v1/tools/hlm_manual_long_real_test_watch_continuous_v1.sh"
)


@pytest.fixture
def tg34_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield tmp_path


def _confirmed_session(**extra: object) -> dict:
    ledger = replay_ledger(fixture_doge_ref_a(setup_id=_BASE), hedge_setup_id=_BASE, symbol=_SYM, data_source="TEST")
    snap = {
        "status": "CONFIRMED",
        "schema": "hlm_confirmed_position_snapshot_v1",
        "ledger_revision": ledger.ledger_revision,
        "long_qty": format(ledger.long_qty, "f"),
        "short_qty": format(ledger.short_qty, "f"),
        "long_avg": "0.06",
        "short_avg": "0.058",
        "position_revision": "posrev-tg34",
    }
    doc = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 34,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "confirmed_position_snapshot": snap,
        "manual_exit_overrides": {"long_tp": "0.081", "short_sl": "0.055"},
        "manual_exit_override_meta": {"long_tp": {"price": "0.081"}},
        "applied_exit_revision": "old-rev",
    }
    doc.update(extra)
    return doc


def test_worker_fill_override_unset_persist_reload_be_recalc(tg34_env):
    save_real_session(_confirmed_session())
    on_disk = load_real_session(_SYM, _LIVE) or {}
    assert on_disk.get("manual_exit_overrides")

    working = dict(on_disk)
    assert clear_manual_overrides_on_confirmed_fill(working, applied_execution_ids=["fill-tg34-1"])
    patch = dict(working)
    patch["manual_exit_overrides"] = SESSION_PATCH_UNSET
    patch["manual_exit_override_meta"] = SESSION_PATCH_UNSET
    persist_real_session_patch(_SYM, _LIVE, patch)

    reloaded = load_real_session(_SYM, _LIVE) or {}
    assert "manual_exit_overrides" not in reloaded
    assert "manual_exit_override_meta" not in reloaded

    ledger = replay_ledger(fixture_doge_ref_a(setup_id=_BASE), hedge_setup_id=_BASE, symbol=_SYM, data_source="TEST")
    levels_before = build_real_exit_levels(
        session_doc=on_disk, preview={"strategy": {}}, setup_id=_LIVE, symbol=_SYM
    )
    levels_after = build_real_exit_levels(
        session_doc=reloaded, preview={"strategy": {}}, setup_id=_LIVE, symbol=_SYM
    )
    assert levels_before.get("long_tp_price") == "0.081"
    assert levels_after.get("long_tp_price") != "0.081"

    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_LIVE,
        session_doc=reloaded,
        preview={"strategy": {}},
        ledger=ledger,
        position_snapshot=None,
        existing_legs=reloaded.get("exit_legs") or {},
    )
    assert prep.get("exit_levels", {}).get("long_tp_price") != "0.081"


def test_legitimate_manual_amendment_after_fill_clear_persists(tg34_env):
    save_real_session(_confirmed_session())
    base = load_real_session(_SYM, _LIVE) or {}
    working = dict(base)
    clear_manual_overrides_on_confirmed_fill(working, applied_execution_ids=["fill-2"])
    patch = dict(working)
    patch["manual_exit_overrides"] = SESSION_PATCH_UNSET
    patch["manual_exit_override_meta"] = SESSION_PATCH_UNSET
    persist_real_session_patch(_SYM, _LIVE, patch)

    def _re_amend(doc: dict) -> None:
        bind_manual_override_meta(doc, leg="long_tp", price="0.05040")

    mutate_real_session(_SYM, _LIVE, _re_amend)
    final = load_real_session(_SYM, _LIVE) or {}
    assert final.get("manual_exit_overrides", {}).get("long_tp") == "0.05040"


def test_partial_tp_terminal_display_before_tp_active_lifecycle_lag(tg34_env):
    sess = {
        "hedge_lifecycle_p1hfg": {
            "tp_state": "TP_ACTIVE",
            "tp_ack": True,
            "tp_order_id": "tp-filled-terminal",
            "first_tp_done": True,
        },
        "order_map": {
            "ll-tp": {
                "order_id": "tp-filled-terminal",
                "hedge_action": "hedge_close_25",
                "chart_kind": "hedge_close_25_real",
            }
        },
    }
    terminal_display = {"is_terminal": True, "confirmed_trigger_price": "0.05028", "order_qty": "125"}
    assert not partial_tp_order_display_active(sess, order_display=terminal_display)
    preview = {
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "ll-tp",
                "trigger_price_exchange": "0.05028",
            }
        ]
    }
    with patch(
        "research_charts.hlm_live_real_projection_v1.project_owned_order_display",
        return_value=terminal_display,
    ):
        row = build_real_partial_tp_overlay(symbol=_SYM, setup_id=_LIVE, session=sess, preview=preview)
    assert row is None


def test_partial_tp_active_non_terminal_still_shown(tg34_env):
    sess = {
        "hedge_lifecycle_p1hfg": {
            "tp_state": "TP_ACTIVE",
            "tp_ack": True,
            "tp_order_id": "tp-open",
        },
    }
    assert partial_tp_order_display_active(sess, order_display={"is_terminal": False})


def _opening_writes_blocked_json_true(line: str) -> bool:
    """Mirror hedge_line_manager_v1/tools/hlm_manual_long_real_test_watch_continuous_v1.sh."""

    def walk(o: object) -> bool:
        if isinstance(o, dict):
            if o.get("opening_writes_blocked") is True:
                return True
            return any(walk(v) for v in o.values())
        if isinstance(o, list):
            return any(walk(v) for v in o)
        return False

    try:
        doc = json.loads(line)
    except json.JSONDecodeError:
        return False
    return walk(doc)


def test_monitor_opening_writes_blocked_structured_only(tg34_env):
    script = _MONITOR_SH.read_text(encoding="utf-8")
    assert "opening_writes_blocked_json_true" in script
    false_positive = json.dumps(
        {
            "event": "gate_eval",
            "opening_writes_blocked": False,
            "payload": {"feature_enabled": True, "actual_exchange_writes": 1},
        }
    )
    true_positive = json.dumps({"opening_writes_blocked": True, "symbol": _SYM})
    assert not _opening_writes_blocked_json_true(false_positive)
    assert _opening_writes_blocked_json_true(true_positive)


def test_chart_exit_drag_routes_both_legs_after_partial_tp(tg34_env, monkeypatch):
    """C trace: chart gesture reaches live_real_exit_drag for both legs (dispatch RCA in checkpoint)."""
    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            long_tp_price=Decimal("0.05031"),
            short_sl_price=Decimal("0.05029"),
            applied_revision="be-rev",
            dynamic_exits_armed=True,
            initial_long_tp_price=Decimal("0.05024"),
        )
    )
    save_real_session(
        _confirmed_session(
            hedge_lifecycle_p1hfg={
                "tp_state": "TP_ACTIVE",
                "tp_ack": True,
                "tp_order_id": "tp-done",
                "first_tp_done": True,
            },
        )
    )
    ws = SimpleNamespace(symbol=_SYM)
    ws.snapshot = lambda: {"symbol": _SYM}
    st = {
        "symbol": _SYM,
        "hedge_setup_id": _BASE,
        "combined_be": {"price": "0.05030", "calculation_status": "ok"},
        "exits": {"long_tp_price": "0.05031", "short_sl_price": "0.05029"},
    }
    monkeypatch.setattr("research_charts.hlm_hedge_service_v1.hlm_status", lambda *a, **k: st)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1.exit_orders_enabled", lambda: False)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1.hlm_dev.sim_mode_enabled", lambda: True)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1._short_open", lambda status: True)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1._be_unavailable", lambda status: False)
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.real_session_active", lambda *_a, **_k: True)

    captured: list[str] = []

    def _fake_drag(body: dict) -> dict:
        captured.append(str(body.get("leg")))
        if body.get("leg") == "short_sl":
            return {"ok": False, "exchange_succeeded": False, "error": "short_size_zero"}
        return {"ok": True, "exchange_succeeded": True, "confirmed_price": body.get("price")}

    monkeypatch.setattr("research_charts.hlm_live_service_v1.live_real_exit_drag", _fake_drag)

    long_out = handle_exit_chart_event(
        ws,
        {"type": "drag", "overlay_id": overlay_id(_BASE, "long_tp"), "price": "0.05035", "symbol": _SYM},
    )
    short_out = handle_exit_chart_event(
        ws,
        {"type": "drag", "overlay_id": overlay_id(_BASE, "short_sl"), "price": "0.05027", "symbol": _SYM},
    )
    assert captured == ["long_tp", "short_sl"]
    assert long_out.get("success") is True
    assert short_out.get("success") is False