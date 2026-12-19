"""UI-2 — retire execution-order chart lines; preserve confirmed position references."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays
from research_charts.hlm_hedge_overlay_exclusivity_v1 import (
    filter_canonical_suppressed_drawing_overlays,
    sim_hline_suppressed_for_canonical_real,
)
from research_charts.hlm_live_close_rest_overlay_v1 import build_real_close_rest_overlay
from research_charts.hlm_live_hedge_overlay_v1 import build_real_hedge_open_overlay
from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay
from research_charts.hlm_live_real_be_exit_overlay_v1 import append_real_be_exit_overlays
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_rehedge_overlay_v1 import build_real_rehedge_overlay
from research_charts.hlm_live_terminal_order_chart_v1 import (
    initial_long_tp_drawing_retired,
    overlay_is_confirmed_position_reference,
    overlay_is_pending_limit_entry_order,
    partial_tp_order_display_active,
    strip_terminal_hedge_action_overlays,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_SETUP = "hlm-dogeusdt-ui2"
_LIVE = f"{_SETUP}-live"


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_DEV_SIM_MODE", "1")
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path().write_text(json.dumps({_SYM: _SETUP}), encoding="utf-8")
    yield


def _snap(*, long_q: str, short_q: str, long_avg: str = "0.04842", short_avg: str = "0.04842") -> dict:
    return {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": "confirmed",
        "trade_generation": 16,
        "long_qty": long_q,
        "short_qty": short_q,
        "long_avg": long_avg,
        "short_avg": short_avg,
        "fees_paid": "0.01",
        "realized_gross_pnl": "0",
        "funding_net": "0",
        "ledger_revision": "ui2-rev",
        "position_revision": "ui2-pos",
        "fill_count": 10,
    }


def _session(
    *,
    lc: dict | None = None,
    snap: dict | None = None,
    exit_legs: dict | None = None,
    order_map: dict | None = None,
    dynamic_armed: bool = False,
) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 16,
        "real_session_active": True,
        "dynamic_exits_armed": dynamic_armed,
        "hedge_lifecycle_p1hfg": dict(lc or {}),
        "confirmed_position_snapshot": dict(snap or _snap(long_q="500", short_q="250")),
        "exit_legs": dict(exit_legs or {}),
        "order_map": dict(order_map or {}),
    }


def _sim_hline(*, drawing_id: str, action: str, price: float = 0.05) -> dict:
    return {
        "id": f"{drawing_id}:line",
        "type": "line",
        "kind": "horizontal",
        "symbol": _SYM,
        "price": price,
        "metadata": {
            "drawing_id": drawing_id,
            "hedge_action": action,
            "hedge_setup_id": _SETUP,
            "owner": "HLM_SIM",
        },
        "visible": True,
    }


def test_hedge_fill_retires_trigger_line_preserves_short_position(env):
    sess = _session(
        lc={
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "hedge_order_id": "hedge-oid-1",
        },
        snap=_snap(long_q="500", short_q="250"),
        order_map={
            "ho-ref": {
                "order_id": "hedge-oid-1",
                "hedge_action": "hedge_open_50",
                "confirmed_trigger_price": "0.04900",
            }
        },
    )
    preview = {
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "ho-ref",
                "trigger_price_exchange": "0.04900",
                "sim_drawing_id": "sim-hedge",
            }
        ]
    }
    assert build_real_hedge_open_overlay(symbol=_SYM, setup_id=_LIVE, session=sess, preview=preview) is None
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=sess)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in overlays}
    assert "hedge_open_real" not in kinds
    assert "short_entry_real" in kinds
    short = next(o for o in overlays if (o.get("metadata") or {}).get("hlm_exit_kind") == "short_entry_real")
    assert overlay_is_confirmed_position_reference(short)
    assert short["metadata"]["position_qty"] == "250"
    assert short["metadata"]["representation"] == "position_reference"


def test_partial_tp_fill_retires_order_line_short_position_qty_updates(env):
    sess_after_tp = _session(
        lc={
            "tp_state": "TP_FILLED",
            "tp_ack": True,
            "tp_order_id": "tp-old",
            "first_tp_done": True,
        },
        snap=_snap(long_q="500", short_q="125", short_avg="0.04850"),
        order_map={
            "tp-ref": {
                "order_id": "tp-old",
                "hedge_action": "hedge_close_25",
                "chart_kind": "hedge_close_25_real",
                "confirmed_trigger_price": "0.05028",
            }
        },
    )
    preview = {
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "tp-ref",
                "trigger_price_exchange": "0.05028",
                "sim_drawing_id": "sim-tp",
            }
        ]
    }
    assert not partial_tp_order_display_active(sess_after_tp)
    assert (
        build_real_partial_tp_overlay(symbol=_SYM, setup_id=_LIVE, session=sess_after_tp, preview=preview)
        is None
    )
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=sess_after_tp)
    assert "short_entry_real" in {(o.get("metadata") or {}).get("hlm_exit_kind") for o in overlays}
    short = next(o for o in overlays if (o.get("metadata") or {}).get("hlm_exit_kind") == "short_entry_real")
    assert short["metadata"]["position_qty"] == "125"
    assert short["axis_price_label"] == "0.04850"


def test_new_partial_tp_after_cycle_not_suppressed_by_old_terminal(env):
    sess = _session(
        lc={
            "tp_state": "TP_ACTIVE",
            "tp_ack": True,
            "tp_order_id": "tp-new",
            "first_tp_done": True,
        },
        snap=_snap(long_q="500", short_q="200"),
        order_map={
            "tp-ref-2": {
                "order_id": "tp-new",
                "hedge_action": "hedge_close_25",
                "chart_kind": "hedge_close_25_real",
                "confirmed_trigger_price": "0.05100",
            }
        },
    )
    preview = {
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "tp-ref-2",
                "trigger_price_exchange": "0.05100",
                "sim_drawing_id": "sim-tp-2",
            }
        ]
    }
    assert partial_tp_order_display_active(sess)
    row = build_real_partial_tp_overlay(symbol=_SYM, setup_id=_LIVE, session=sess, preview=preview)
    assert row is not None
    assert row["metadata"]["order_id"] == "tp-new"


def test_initial_long_tp_retired_only_on_confirmed_dynamic_replacement(env):
    armed_only = _session(dynamic_armed=True, exit_legs={})
    assert not initial_long_tp_drawing_retired(armed_only)
    replaced = _session(
        dynamic_armed=True,
        exit_legs={
            "long_tp": {
                "exchange_confirmed_price": "0.04860",
                "confirmed_price": "0.04860",
                "confirmation_status": "exchange_confirmed",
                "exit_phase_owner": "dynamic",
            }
        },
    )
    assert initial_long_tp_drawing_retired(replaced)
    cancelled = _session(
        exit_legs={
            "long_tp": {
                "sync_status": "exchange_cancelled",
            }
        },
    )
    assert initial_long_tp_drawing_retired(cancelled)


def test_filter_suppresses_terminal_sim_strips_not_position(env):
    sess = _session(
        lc={"hedge_state": "HEDGE_FILLED", "hedge_cum_filled_qty": "250"},
        snap=_snap(long_q="500", short_q="250"),
    )
    preview: dict = {"action_lines": []}
    assert sim_hline_suppressed_for_canonical_real(
        sess,
        preview,
        "sim-hedge",
        {"hedge_action": "hedge_open_50"},
    )
    overlays = [
        _sim_hline(drawing_id="sim-hedge", action="hedge_open_50"),
        {
            "id": overlay_id(_SETUP, "short_entry_real"),
            "metadata": {"hlm_exit_kind": "short_entry_real", "representation": "position_reference"},
        },
    ]
    out = filter_canonical_suppressed_drawing_overlays(overlays, symbol=_SYM, session=sess, preview=preview)
    kinds = [str((o.get("metadata") or {}).get("hlm_exit_kind") or "") for o in out]
    assert "sim-hedge:line" not in [o.get("id") for o in out]
    assert "short_entry_real" in kinds


def test_strip_terminal_preserves_long_and_dynamic_exit_overlays(env):
    sess = _session(lc={"tp_state": "TP_FILLED", "tp_ack": True})
    overlays = [
        _sim_hline(drawing_id="sim-tp", action="hedge_close_25"),
        {
            "id": overlay_id(_SETUP, "long_tp"),
            "metadata": {"hlm_exit_kind": "long_tp"},
        },
        {
            "id": overlay_id(_SETUP, "short_sl"),
            "metadata": {"hlm_exit_kind": "short_sl"},
        },
        {
            "id": overlay_id(_SETUP, "short_entry_real"),
            "metadata": {"hlm_exit_kind": "short_entry_real", "representation": "position_reference"},
        },
    ]
    out = strip_terminal_hedge_action_overlays(
        overlays, hedge_action="hedge_close_25", hedge_setup_id=_SETUP
    )
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in out}
    assert "long_tp" in kinds
    assert "short_sl" in kinds
    assert "short_entry_real" in kinds
    assert all(
        (o.get("metadata") or {}).get("hedge_action") != "hedge_close_25"
        for o in out
        if (o.get("metadata") or {}).get("hlm_exit_kind") != "hedge_close_25_real"
    )


def test_close_rest_and_rehedge_terminal_hide_execution_not_position(env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_rehedge_overlay_v1.rehedge_execution_enabled",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_rehedge_overlay_v1.find_rehedge_preview_line",
        lambda p: (p or {}).get("action_lines", [None])[0],
    )
    sess = _session(
        lc={
            "close_rest_state": "CLOSE_REST_FILLED",
            "close_rest_order_id": "cr-1",
            "rehedge_state": "REHEDGE_FILLED",
            "rehedge_order_id": "rh-1",
        },
        snap=_snap(long_q="500", short_q="100"),
        order_map={
            "cr": {"order_id": "cr-1", "hedge_action": "hedge_close_rest", "confirmed_trigger_price": "0.049"},
            "rh": {"order_id": "rh-1", "hedge_action": "re_hedge_50", "confirmed_trigger_price": "0.051"},
        },
    )
    preview = {
        "action_lines": [
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh", "trigger_price_exchange": "0.051"},
        ]
    }
    assert build_real_close_rest_overlay(symbol=_SYM, setup_id=_LIVE, session=sess) is None
    assert build_real_rehedge_overlay(symbol=_SYM, setup_id=_LIVE, session=sess, preview=preview) is None
    be = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=sess)
    assert any((o.get("metadata") or {}).get("hlm_exit_kind") == "short_entry_real" for o in be)


def test_long_position_line_preserved_while_qty_positive(env, monkeypatch):
    """LONG primary open long uses long_limit_real; qty>0 must survive terminal hedge strip."""
    sess = _session(
        lc={"hedge_state": "HEDGE_FILLED"},
        snap=_snap(long_q="500", short_q="250"),
    )
    save_real_session(sess)
    long_pos = {
        "id": overlay_id(_SETUP, "long_limit_real"),
        "metadata": {
            "hlm_exit_kind": "long_limit_real",
            "representation": "position_reference",
            "position_qty": "500",
        },
    }
    stripped = strip_terminal_hedge_action_overlays(
        [long_pos, _sim_hline(drawing_id="h", action="hedge_open_50")],
        hedge_action="hedge_open_50",
        hedge_setup_id=_SETUP,
    )
    assert any(o.get("id") == long_pos["id"] for o in stripped)


def test_zero_confirmed_short_qty_removes_position_line(env):
    sess = _session(
        lc={"hedge_state": "HEDGE_FILLED", "hedge_cum_filled_qty": "250", "close_rest_done": True},
        snap=_snap(long_q="500", short_q="0", short_avg="0"),
    )
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=sess)
    assert not any((o.get("metadata") or {}).get("hlm_exit_kind") == "short_entry_real" for o in overlays)


def test_stale_cum_fill_does_not_resurrect_closed_short_position(env):
    sess = _session(
        lc={"hedge_state": "CLOSE_REST_FILLED", "hedge_cum_filled_qty": "250", "close_rest_done": True},
        snap=_snap(long_q="500", short_q="0"),
    )
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=sess)
    assert not any((o.get("metadata") or {}).get("hlm_exit_kind") == "short_entry_real" for o in overlays)


def test_pending_long_limit_not_classified_as_position_reference(env):
    pending = {
        "metadata": {
            "hlm_exit_kind": "long_limit_real",
            "pending_entry": True,
            "limit_qty": "500",
            "draggable": True,
        }
    }
    assert overlay_is_pending_limit_entry_order(pending)
    assert not overlay_is_confirmed_position_reference(pending)
    position_long = {
        "metadata": {
            "hlm_exit_kind": "long_entry_real",
            "representation": "position_reference",
            "position_qty": "500",
            "draggable": False,
        }
    }
    assert overlay_is_confirmed_position_reference(position_long)


def test_mirrored_snapshot_drives_hedge_position_line_regardless_of_side_label(env):
    """SHORT_PRIMARY hedge long qty would use long_qty in snapshot; same builder path."""
    sess = _session(
        snap=_snap(long_q="300", short_q="0", long_avg="0.04", short_avg="0"),
        lc={},
    )
    sess["confirmed_position_snapshot"]["short_qty"] = "0"
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=sess)
    assert not any((o.get("metadata") or {}).get("hlm_exit_kind") == "short_entry_real" for o in overlays)
    sess2 = _session(snap=_snap(long_q="0", short_q="180", short_avg="0.042"))
    sess2["confirmed_position_snapshot"]["long_qty"] = "0"
    overlays2 = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=sess2)
    short = next(
        o for o in overlays2 if (o.get("metadata") or {}).get("hlm_exit_kind") == "short_entry_real"
    )
    assert short["metadata"]["position_qty"] == "180"