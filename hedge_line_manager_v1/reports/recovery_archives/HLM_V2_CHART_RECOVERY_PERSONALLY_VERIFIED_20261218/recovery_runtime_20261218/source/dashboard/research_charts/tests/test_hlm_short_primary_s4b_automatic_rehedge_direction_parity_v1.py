"""S4B — SHORT automatic re-hedge direction parity (placement + reactive guards)."""

from __future__ import annotations

import os
import time
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_state_snapshot_v1 import CONFIRMED_ACTIVE
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, REHEDGE_ACTIVE, TP_ACTIVE
from research_charts.hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_conditional_prepare_v1 import prepare_line_order
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_mock_session_v1 import open_mock_session
from research_charts.hlm_live_rehedge_coordination_v1 import (
    detect_over_hedge,
    hedge_leg_at_or_above_target,
    plan_close_rest_cancel_for_rehedge_fill,
    process_rehedge_coordination_tick_v1,
)
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_live_rehedge_validation_v1 import validate_rehedge_line_placement
from research_charts.hlm_live_exit_order_coordination_v1 import (
    cancel_obsolete_partial_tp_sibling,
    process_exit_order_coordination_v1,
)
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_live_service_v1 import live_prepare
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_RE_HEDGE_50,
    require_coordinator_write_authorization,
)
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_Q0 = Decimal("400")
_REPO = Path(__file__).resolve().parents[4]

_ENTRY = Decimal("0.1000")
_HEDGE = Decimal("0.1010")
_PARTIAL_TP = Decimal("0.1020")
_REHEDGE = Decimal("0.1040")


def _short_action_preview():
    return {
        "primary_side": "short",
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "tp-ref",
                "trigger_price_exchange": format(_PARTIAL_TP, "f"),
                "trigger_direction": "up",
            },
            {
                "hedge_action": "re_hedge_50",
                "live_line_ref": "rh-ref",
                "trigger_price_exchange": format(_REHEDGE, "f"),
                "trigger_direction": "up",
            },
        ],
    }


@pytest.fixture
def parity_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "parity")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv(
        "HLM_LIVE_MOCK_EXEC_DATA_DIR",
        str(paths["real_exec"]),
    )
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(_REPO / "pools+ob+delta_bot")),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    for act, px, d in (
        ("hedge_open_50", float(_HEDGE), DIRECTION_UP),
        ("hedge_close_25", float(_PARTIAL_TP), DIRECTION_UP),
        ("hedge_close_rest", float(_ENTRY), DIRECTION_DOWN),
        ("re_hedge_50", float(_REHEDGE), DIRECTION_UP),
    ):
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    yield ws, paths


def _session_tp_acked(**over) -> dict:
    base = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "primary_side": "short",
        "trade_generation": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "accounting": {"long_qty": "200", "short_qty": "400"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "200",
            "observed_rest_short_qty": "400",
            "snapshot_timestamp": 9_999_999_999.0,
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-doge-live",
            "trade_generation": 1,
        },
        "pending_intent": {
            "action_id": "pi-tp-1",
            "action": "HEDGE_CLOSE_25",
            "status": "acked",
        },
        "order_map": {"tp-ref": {"order_id": "tp-oid-1", "hedge_action": "hedge_close_25"}},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "tp_order_id": "tp-oid-1",
            "tp_submitted_qty": "100",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
        },
    }
    base.update(over)
    return base


def _snap(**kw) -> LiveExchangeSnapshot:
    base = dict(
        symbol="DOGEUSDT",
        data_source="MOCK",
        variant="B",
        long_qty=Decimal("200"),
        long_avg=None,
        short_avg=None,
        short_qty=_Q0,
        planned_q0=_Q0,
        open_orders=[],
        last_price=Decimal("0.1030"),
        hedge_close_25_fill_confirmed=False,
    )
    base.update(kw)
    return LiveExchangeSnapshot(**base)


def test_long_placement_validation_unchanged():
    ok_long = validate_rehedge_line_placement(
        preview={
            "action_lines": [
                {"hedge_action": "hedge_close_25", "trigger_price_exchange": "0.05506"},
                {"hedge_action": "re_hedge_50", "trigger_price_exchange": "0.05480"},
            ]
        }
    )
    assert ok_long["ok"] is True
    bad_long = validate_rehedge_line_placement(
        preview={
            "action_lines": [
                {"hedge_action": "hedge_close_25", "trigger_price_exchange": "0.04300"},
                {"hedge_action": "re_hedge_50", "trigger_price_exchange": "0.04400"},
            ]
        }
    )
    assert bad_long["ok"] is False and bad_long["error"] == "rehedge_must_be_below_partial_tp"


def test_short_placement_above_partial_tp():
    preview = _short_action_preview()
    ok = validate_rehedge_line_placement(preview=preview, session_doc={"primary_side": "short"})
    assert ok["ok"] is True
    assert Decimal(ok["rehedge_trigger"]) > Decimal(ok["partial_tp_trigger"])
    bad = validate_rehedge_line_placement(
        preview={
            **preview,
            "action_lines": [
                preview["action_lines"][0],
                {
                    **preview["action_lines"][1],
                    "trigger_price_exchange": "0.10100",
                },
            ],
        },
        session_doc={"primary_side": "short"},
    )
    assert bad["ok"] is False and bad["error"] == "rehedge_must_be_above_partial_tp"


def test_automatic_rehedge_coordinator_and_submit(parity_env, monkeypatch):
    import time as _time
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: LivePriceSnapshot(
            symbol="DOGEUSDT",
            last_price=Decimal("0.1030"),
            mark_price=Decimal("0.1030"),
            source="TEST",
            fetched_at=_time.time(),
        ),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [
            {
                "orderId": "rh-new",
                "side": "Buy",
                "qty": "100",
                "triggerPrice": "0.10400",
                "reduceOnly": False,
                "orderStatus": "Untriggered",
                "positionIdx": 1,
            }
        ],
    )
    preview = _short_action_preview()
    doc = _session_tp_acked()
    gate = require_coordinator_write_authorization(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        action=ACTION_RE_HEDGE_50,
        accounting_long=Decimal("200"),
        accounting_short=_Q0,
        open_orders=[],
        preview=preview,
        source_path="test_short_auto_rehedge",
        stage_pending=False,
    )
    assert gate.get("authorized"), gate
    captured: list = []

    def _submit(prep):
        captured.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "rh-new"},
        }

    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=preview,
        accounting=type("A", (), {"long_qty": Decimal("200"), "short_qty": _Q0})(),
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
    )
    assert out.get("skipped") is False, out
    assert captured, "expected automatic re-hedge submit"
    body = captured[0]["body"]
    assert body["side"] == "Buy"
    assert int(body["positionIdx"]) == 1
    assert body["qty"] == "100"
    assert doc["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_ACTIVE


def test_automatic_rehedge_rejects_inverted_short_line(parity_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: type("P", (), {"last_price": Decimal("0.1030"), "mark_price": Decimal("0.1030")})(),
    )
    preview = _short_action_preview()
    preview["action_lines"][1]["trigger_price_exchange"] = "0.10100"
    doc = _session_tp_acked()
    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=preview,
        accounting=type("A", (), {"long_qty": Decimal("200"), "short_qty": _Q0})(),
        executor=MagicMock(),
        submit_rehedge_fn=MagicMock(),
    )
    assert out.get("reason") == "rehedge_must_be_above_partial_tp"


def test_short_over_hedge_blocks_opening_writes_not_live_orders(parity_env, monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    crit = detect_over_hedge(
        symbol="DOGEUSDT",
        long_qty=Decimal("300"),
        short_qty=_Q0,
        lifecycle={},
        session_doc={"primary_side": "short"},
    )
    assert crit and crit["code"] == "OVER_HEDGE"
    assert crit["target_long"] == "200"
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "primary_side": "short",
        "accounting": {"long_qty": "300", "short_qty": "400"},
        "hedge_lifecycle_p1hfg": {},
    }
    out = process_rehedge_coordination_tick_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=_short_action_preview(),
        accounting=type("A", (), {"long_qty": Decimal("300"), "short_qty": _Q0})(),
        executor=None,
        open_orders=[],
        submit_qty_amend_fn=None,
        cancel_close_rest_fn=None,
    )
    assert out.get("over_hedge")
    assert doc["hedge_lifecycle_p1hfg"].get("opening_writes_blocked") is True


def test_short_full_hedge_restored_cancels_obsolete_partial_tp(parity_env):
    preview = _short_action_preview()
    doc = {
        "primary_side": "short",
        "symbol": "DOGEUSDT",
        "order_map": {
            "tp-ref": {"order_id": "pt-1", "hedge_action": "hedge_close_25"},
            "close_rest_auto_v1": {"order_id": "cr-1", "hedge_action": "hedge_close_rest"},
        },
        "hedge_lifecycle_p1hfg": {
            "rehedge_state": REHEDGE_ACTIVE,
            "close_rest_state": "CLOSE_REST_ACTIVE",
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "tp_order_id": "pt-1",
        },
    }
    assert hedge_leg_at_or_above_target(
        symbol="DOGEUSDT",
        long_qty=Decimal("200"),
        short_qty=_Q0,
        primary_side="short",
    )
    pt_calls: list[str] = []

    def _cancel(row):
        pt_calls.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=preview,
        accounting=type("A", (), {"long_qty": Decimal("200"), "short_qty": _Q0})(),
        executor=MagicMock(),
        open_orders=[],
        cancel_partial_tp_fn=_cancel,
    )
    assert pt_calls == ["pt-1"]


def test_e2e_short_tp_then_rehedge_accounting(parity_env, monkeypatch):
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
    from research_charts.hlm_worker_ownership_v1 import classify_event_ownership

    def _px(last: str):
        return LivePriceSnapshot(
            symbol="DOGEUSDT",
            last_price=Decimal(last),
            mark_price=Decimal(last),
            source="TEST",
            fetched_at=time.time(),
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        lambda *a, **k: _px("0.0990"),
    )
    ws, paths = parity_env
    body = {
        "symbol": "DOGEUSDT",
        "planned_long_qty": format(_Q0, "f"),
        "readiness_variant": "B",
        "primary_side": "short",
    }
    from research_charts.hlm_live_entry_preparation_v1 import PREP_FULL_HEDGE
    from research_charts.hlm_live_transfer_v1 import collect_sim_hlines
    from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol

    out = live_prepare(ws, body)
    preview = out["preview"]
    preview["primary_side"] = "short"
    if not preview.get("action_lines"):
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
                "trigger_direction": row["trigger_direction"],
                "trigger_price_raw": format(row["price"], "f"),
                "trigger_price_exchange": format(row["price"], "f"),
            }
            for row in rows
            if row.get("hedge_action")
            in ("hedge_open_50", "hedge_close_25", "hedge_close_rest", "re_hedge_50")
        ]
    rebuild_order_preparation(
        preview,
        body={
            **body,
            "exchange_snapshot": {
                "symbol": "DOGEUSDT",
                "data_source": "MOCK",
                "variant": "B",
                "long_qty": "0",
                "short_qty": format(_Q0, "f"),
                "last_price": "0.0990",
                "mark_price": "0.0990",
            },
        },
    )
    sid = preview["live_setup_id"]
    setup = sid.replace("-live", "")
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(preview)
    st = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    entry_oid = st["placed_orders"][0]["order_id"]
    sess.fill_order(entry_oid, price=format(_ENTRY, "f"))

    def _fill_cond(prep_out, hedge_action: str, price: str):
        link = str(prep_out.get("order_link_id") or "")
        owner = classify_event_ownership(
            order_link_id=link, symbol="DOGEUSDT", active_setups={"DOGEUSDT": setup}
        )
        placed = sess.book.place_prepared(prep_out, hedge_action=hedge_action)
        sess.fill_order(placed["order_id"], price=price)
        return owner

    ho_line = {
        **next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_open_50"),
        "trigger_direction": DIRECTION_UP,
        "trigger_price_exchange": format(_HEDGE, "f"),
        "trigger_price_raw": format(_HEDGE, "f"),
    }
    ho_prep = prepare_line_order(
        line=ho_line,
        preview=preview,
        snap=_snap(long_qty=Decimal("0"), short_qty=_Q0, last_price=Decimal("0.0990")),
        session_doc={"primary_side": "short"},
    )
    assert ho_prep.get("ok")
    _fill_cond(ho_prep, "hedge_open_50", format(_HEDGE, "f"))
    assert sess.book.long_qty == Decimal("200")

    tp_line = next(l for l in preview["action_lines"] if l["hedge_action"] == "hedge_close_25")
    tp_prep = prepare_line_order(
        line=tp_line,
        preview=preview,
        snap=_snap(long_qty=Decimal("200"), short_qty=_Q0),
        session_doc={"primary_side": "short"},
    )
    sess.book.place_trading_stop(tp_prep.get("leg") or "long_partial_tp", tp_prep)
    sess.fill_long_hedge_partial_tp_trading_stop(price=format(_PARTIAL_TP, "f"), qty="100")
    assert sess.book.long_qty == Decimal("100")
    assert sess.book.short_qty == _Q0

    assert validate_rehedge_line_placement(preview=preview, session_doc={"primary_side": "short"})["ok"]
    assert sess.book.long_qty == Decimal("100")
    assert sess.book.short_qty == _Q0
    recon = sess.mock_reconcile()
    assert recon.get("ok") and recon.get("mismatches") == []