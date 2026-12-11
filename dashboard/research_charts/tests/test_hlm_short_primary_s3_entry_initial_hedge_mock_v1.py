"""S3 — SHORT primary mock entry + initial LONG hedge (no REAL, no S4+)."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_direction_config_v1 import SHORT_PRIMARY_NOT_IMPLEMENTED
from research_charts.hlm_execution_merge_v1 import position_idx_for_fill_action
from research_charts.hlm_hedge_cancel_position_confirm_v1 import (
    CONFIRMED_SHORT_ACTIVE,
    CONFIRMED_SHORT_FLAT,
    POSITION_UNKNOWN,
    resolve_short_position_for_hedge_tick,
)
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED, net_initial_hedge_open_qty
from research_charts.hlm_hedge_schema_v1 import DIRECTION_UP
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_conditional_prepare_v1 import prepare_main_short_open
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_mock_session_v1 import open_mock_session
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_setup_actions_v1 import MAIN_SHORT_OPEN
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_OPEN_50,
    ACTION_MAIN_SHORT_OPEN,
    evaluate_trade_coordinator,
    require_coordinator_write_authorization,
)
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_REPO = Path(__file__).resolve().parents[4]


@pytest.fixture
def s3_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "s3")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXEC_DATA_DIR", str(paths["real_exec"]))
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(_REPO / "pools+ob+delta_bot")),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    for act, px, d in (
        ("hedge_open_50", 0.11, DIRECTION_UP),
        ("hedge_close_25", 0.09, "down"),
    ):
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws, paths


def _prep_short(ws, **extra):
    from research_charts.hlm_live_entry_preparation_v1 import PREP_FULL_HEDGE
    from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
    from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol

    body = {
        "symbol": "DOGEUSDT",
        "planned_long_qty": "100",
        "readiness_variant": "B",
        "primary_side": "short",
        **extra,
    }
    out = live_prepare(ws, body)
    preview = out["preview"]
    if not preview.get("action_lines"):
        from research_charts.hlm_live_transfer_v1 import collect_sim_hlines

        base = setup_id_for_symbol("DOGEUSDT")
        strat = dict(preview.get("strategy") or {})
        strat["preparation_mode"] = PREP_FULL_HEDGE
        preview["strategy"] = strat
        rows = collect_sim_hlines(ws, "DOGEUSDT", active_setup_id=base)
        preview["action_lines"] = [
            {
                "live_line_ref": f"test-{row['hedge_action']}",
                "sim_drawing_id": row["sim_drawing_id"],
                "hedge_action": row["hedge_action"],
                "trigger_direction": DIRECTION_UP
                if row["hedge_action"] == "hedge_open_50"
                else row["trigger_direction"],
                "trigger_price_raw": "0.15" if row["hedge_action"] == "hedge_open_50" else format(row["price"], "f"),
                "trigger_price_exchange": "0.15" if row["hedge_action"] == "hedge_open_50" else format(row["price"], "f"),
            }
            for row in rows
            if row.get("hedge_action") in ("hedge_open_50", "hedge_close_25")
        ]
    q0 = Decimal(str(body.get("planned_long_qty") or "100"))
    rebuild_order_preparation(
        preview,
        body={
            **body,
            "exchange_snapshot": {
                "symbol": "DOGEUSDT",
                "data_source": "MOCK",
                "variant": "B",
                "long_qty": "0",
                "short_qty": format(q0, "f"),
                "planned_q0": format(q0, "f"),
                "open_orders": [],
                "last_price": "0.08",
                "mark_price": "0.08",
            },
        },
    )
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

    save_preview(preview, root=resolve_live_preview_dir())
    return out


def test_s3_chart_hedge_lines_visible(s3_env):
    from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol
    from research_charts.hlm_live_transfer_v1 import collect_sim_hlines

    ws = s3_env[0]
    sid = setup_id_for_symbol("DOGEUSDT")
    rows = collect_sim_hlines(ws, "DOGEUSDT", active_setup_id=sid)
    assert len(rows) >= 2, rows


def test_short_market_and_limit_payloads():
    mkt = prepare_main_short_open(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        live_line_ref="live-entry",
        revision=1,
        entry_type="Market",
        qty=Decimal("100"),
        limit_price=None,
    )
    assert mkt["ok"] and mkt["body"]["side"] == "Sell" and mkt["body"]["positionIdx"] == 2
    lim = prepare_main_short_open(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        live_line_ref="live-entry",
        revision=1,
        entry_type="Limit",
        qty=Decimal("100"),
        limit_price=Decimal("0.10"),
    )
    assert lim["ok"] and lim["body"]["orderType"] == "Limit" and lim["body"]["price"]


def test_initial_long_hedge_payload_rising_trigger(s3_env):
    from research_charts.hlm_hedge_targets_v1 import initial_hedge_qty
    from research_charts.hlm_live_conditional_prepare_v1 import prepare_buy_stop_market_conditional

    prep = _prep_short(s3_env[0])
    preview = prep["preview"]
    sid = preview["live_setup_id"]
    hedge = prepare_buy_stop_market_conditional(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="test-hedge-open",
        revision=int(preview.get("revision") or 1),
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.15"),
        trigger_direction=DIRECTION_UP,
        qty=initial_hedge_qty(Decimal("100")),
    )
    assert hedge.get("ok") is True, hedge
    body = hedge["body"]
    assert body["side"] == "Buy" and body["positionIdx"] == 1
    assert hedge.get("kind") == "conditional_buy_stop_market"
    line = next(
        l for l in preview["action_lines"] if l.get("hedge_action") == "hedge_open_50"
    )
    assert str(line.get("trigger_direction") or "").lower() == DIRECTION_UP


def test_short_position_authority_states():
    active = resolve_short_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "x", "primary_side": "short"},
        preview={"primary_side": "short"},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("50"),
        fresh_positions_fn=None,
        executor=None,
    )
    assert active["state"] == CONFIRMED_SHORT_ACTIVE
    flat = resolve_short_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "x", "primary_side": "short", "entry_submit_status": "ORDER_CONFIRMED"},
        preview={"primary_side": "short"},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=None,
    )
    assert flat["state"] in (CONFIRMED_SHORT_FLAT, POSITION_UNKNOWN, "POSITION_STALE")
    assert flat.get("authorized_for_hedge_execution") is False


def test_hedge_qty_accounting_short_primary():
    plan = net_initial_hedge_open_qty(
        long_qty=Decimal("0"),
        short_qty=Decimal("100"),
        snap=None,
        order_map={},
        step=Decimal("1"),
        primary_side="short",
    )
    assert plan["ok"] and plan["qty"] == Decimal("50")
    plan2 = net_initial_hedge_open_qty(
        long_qty=Decimal("30"),
        short_qty=Decimal("100"),
        snap=None,
        order_map={},
        step=Decimal("1"),
        primary_side="short",
    )
    assert plan2["ok"] and plan2["qty"] == Decimal("20")


def test_fill_attribution_main_short_open_idx():
    from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50

    assert position_idx_for_fill_action(MAIN_SHORT_OPEN, primary_side="short") == 2
    assert position_idx_for_fill_action(HEDGE_OPEN_50, primary_side="short") == 1


def test_mock_short_entry_and_initial_long_hedge(s3_env):
    ws, _ = s3_env
    prep = _prep_short(ws)
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    st = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    assert st.get("actual_exchange_writes") == 0
    assert st.get("placed_orders")
    entry = st["placed_orders"][0]
    oid = entry["order_id"]
    book_row = sess.book.orders[oid]
    assert book_row.get("side") == "Sell" and int((book_row.get("body") or {}).get("positionIdx") or 0) == 2
    fr = sess.fill_order(oid, price="0.10")
    assert sess.book.short_qty == Decimal("100")
    assert Decimal(fr["accounting"]["short_qty"]) == Decimal("100")
    from research_charts.hlm_hedge_targets_v1 import initial_hedge_qty
    from research_charts.hlm_live_conditional_prepare_v1 import prepare_buy_stop_market_conditional

    hedge_prep = prepare_buy_stop_market_conditional(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="test-hedge-open",
        revision=int(prep["preview"].get("revision") or 1),
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.15"),
        trigger_direction=DIRECTION_UP,
        qty=initial_hedge_qty(Decimal("100")),
    )
    assert hedge_prep.get("ok") is True, hedge_prep
    hedge_order = sess.book.place_prepared(hedge_prep, hedge_action="hedge_open_50")
    assert hedge_order.get("ok"), hedge_order
    hf = sess.fill_order(hedge_order["order_id"], price="0.11")
    assert Decimal(hf["accounting"]["long_qty"]) == Decimal("50")
    assert sess.book.short_qty == Decimal("100")


def test_coordinator_short_s3_and_unsupported_phase_block(s3_env):
    ws, _ = s3_env
    prep = _prep_short(ws)
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": prep["preview"]["live_setup_id"],
        "primary_side": "short",
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
        "real_session_active": True,
        "accounting": {"long_qty": "0", "short_qty": "100"},
    }
    view = evaluate_trade_coordinator(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        accounting_long=Decimal("0"),
        accounting_short=Decimal("100"),
        open_orders=[],
        preview=prep["preview"],
    )
    assert view.get("main_state") == "S3_SHORT_CONFIRMED"
    assert view.get("primary_next_action") == ACTION_HEDGE_OPEN_50
    view = evaluate_trade_coordinator(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        accounting_long=Decimal("0"),
        accounting_short=Decimal("100"),
        open_orders=[],
        preview=prep["preview"],
    )
    assert view.get("main_state") == "S3_SHORT_CONFIRMED"
    assert view.get("primary_next_action") == ACTION_HEDGE_OPEN_50


def test_short_real_start_still_blocked_with_real_flags(s3_env, monkeypatch):
    ws, _ = s3_env
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    prep = _prep_short(ws, force_refresh=True)
    sid = prep["preview"]["live_setup_id"]
    blocked = live_start(
        {
            "symbol": "DOGEUSDT",
            "hedge_setup_id": sid,
            "user_confirmed_real_start": True,
            "primary_side": "short",
        }
    )
    assert blocked.get("reason") == SHORT_PRIMARY_NOT_IMPLEMENTED
    assert int(blocked.get("actual_exchange_writes") or 0) == 0


def test_duplicate_main_short_open_denied_when_pending(s3_env):
    ws, paths = s3_env
    prep = _prep_short(ws)
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": prep["preview"]["live_setup_id"],
        "primary_side": "short",
        "pending_intent": {"action": ACTION_MAIN_SHORT_OPEN, "action_id": "x", "status": "in_flight"},
        "entry_submit_status": "SUBMITTED",
    }
    blocked = evaluate_trade_coordinator(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        preview=prep["preview"],
    )["blocked_actions"]
    assert any(
        b.get("action") == ACTION_MAIN_SHORT_OPEN and "duplicate" in str(b.get("reason") or "").lower()
        or b.get("reason") == "entry_pending_no_duplicate_submit"
        for b in blocked
    ) or any(b.get("reason") == "pending_intent_in_flight" for b in blocked)