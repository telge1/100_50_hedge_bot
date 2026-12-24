"""S4A — session primary direction immutability (worker + mock)."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_direction_config_v1 import (
    PRIMARY_DIRECTION_CONFLICT,
    worker_primary_direction_fill_gate,
)
from research_charts.hlm_direction_config_v1 import SHORT_PRIMARY_NOT_IMPLEMENTED
from research_charts.hlm_live_conditional_prepare_v1 import prepare_main_short_open
from research_charts.hlm_live_mock_session_v1 import open_mock_session
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_service_v1 import live_start
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED
from research_charts.hlm_setup_actions_v1 import MAIN_SHORT_OPEN
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_CLOSE_25,
    require_coordinator_write_authorization,
)
from research_charts.tests.test_hlm_short_primary_s3_entry_initial_hedge_mock_v1 import _prep_short, s3_env
from research_charts.tests.test_hlm_short_primary_s3a_ownership_accounting_mock_v1 import (
    _session_accounting,
)


def test_gate_main_short_requires_explicit_short_session():
    g = worker_primary_direction_fill_gate(
        action=MAIN_SHORT_OPEN,
        session_doc={"symbol": "DOGEUSDT"},
        preview_doc={"primary_side": "short"},
    )
    assert not g.get("allowed") and g.get("reason") == PRIMARY_DIRECTION_CONFLICT


def test_gate_preview_session_conflict():
    g = worker_primary_direction_fill_gate(
        action="HEDGE_OPEN_50",
        session_doc={"primary_side": "long"},
        preview_doc={"primary_side": "short"},
    )
    assert not g.get("allowed") and g.get("detail") == "session_preview_primary_mismatch"


def test_scenario_a_short_entry_authoritative_session(s3_env):
    ws, paths = s3_env
    prep = _prep_short(ws, planned_long_qty="400")
    sid = prep["preview"]["live_setup_id"]
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(prep["preview"])
    st = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    doc = load_real_session("DOGEUSDT", sid, root=paths["real_exec"]) or {}
    assert doc.get("primary_side") == "short"
    oid = st["placed_orders"][0]["order_id"]
    fr = sess.fill_order(oid, price="0.10")
    eng = sess.engine.ensure_setup("DOGEUSDT", sid.replace("-live", ""))
    assert eng.accounting.short_qty == Decimal("400")
    assert any(r.get("applied") in ("applied", True) for r in (fr.get("worker_results") or []))
    doc2 = load_real_session("DOGEUSDT", sid, root=paths["real_exec"]) or {}
    assert doc2.get("primary_side") == "short"


def test_scenario_b_long_hedge_on_short_session(s3_env):
    ws, paths = s3_env
    prep = _prep_short(ws, planned_long_qty="400")
    sid = prep["preview"]["live_setup_id"]
    setup = sid.replace("-live", "")
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(prep["preview"])
    st = sess.start_mock(body={"readiness_variant": "B", "primary_side": "short"})
    oid = st["placed_orders"][0]["order_id"]
    sess.fill_order(oid, price="0.10")
    from research_charts.hlm_hedge_schema_v1 import DIRECTION_UP
    from research_charts.hlm_live_conditional_prepare_v1 import prepare_buy_stop_market_conditional
    from research_charts.hlm_hedge_targets_v1 import initial_hedge_qty

    hp = prepare_buy_stop_market_conditional(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="test-hedge",
        revision=1,
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.15"),
        trigger_direction=DIRECTION_UP,
        qty=initial_hedge_qty(Decimal("400")),
    )
    ho = sess.book.place_prepared(hp, hedge_action="hedge_open_50")
    sess.fill_order(ho["order_id"], price="0.11")
    eng = sess.engine.ensure_setup("DOGEUSDT", setup)
    assert eng.accounting.short_qty == Decimal("400")
    assert eng.accounting.long_qty == Decimal("200")
    acct = _session_accounting(paths, sid)
    assert Decimal(acct["short_qty"]) == Decimal("400")
    assert Decimal(acct["long_qty"]) == Decimal("200")
    assert load_real_session("DOGEUSDT", sid, root=paths["real_exec"]).get("primary_side") == "short"
    recon = sess.mock_reconcile()
    assert recon.get("ok") is True


def test_scenario_c_d_long_session_conflicting_short_preview(s3_env):
    ws, paths = s3_env
    prep = _prep_short(ws, planned_long_qty="100")
    sid = prep["preview"]["live_setup_id"]
    setup = sid.replace("-live", "")
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "primary_side": "long",
            "bias": "LONG",
            "entry_order_link_generation": 1,
        },
        root=paths["real_exec"],
    )
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update({**prep["preview"], "primary_side": "short"})
    short_prep = prepare_main_short_open(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="rogue-entry",
        revision=1,
        entry_type="Market",
        qty=Decimal("100"),
        limit_price=None,
    )
    placed = sess.book.place_prepared(short_prep, hedge_action="main_short_open")
    fr = sess.fill_order(placed["order_id"], price="0.10")
    eng = sess.engine.ensure_setup("DOGEUSDT", setup)
    assert eng.accounting is None or eng.accounting.short_qty == 0
    assert any(
        r.get("applied") == "direction_conflict" or r.get("ownership", {}).get("ownership") == "direction_conflict"
        for r in (fr.get("worker_results") or [])
    ) or any(
        q.get("ownership") == "direction_conflict"
        for q in (eng.quarantine or [])
    )
    doc = load_real_session("DOGEUSDT", sid, root=paths["real_exec"]) or {}
    assert doc.get("primary_side") == "long"


def test_scenario_e_legacy_long_default_blocks_short_entry(s3_env):
    ws, paths = s3_env
    prep = _prep_short(ws)
    sid = prep["preview"]["live_setup_id"]
    setup = sid.replace("-live", "")
    sess = open_mock_session("DOGEUSDT", sid)
    sess.preview.update(prep["preview"])
    short_prep = prepare_main_short_open(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref="no-init",
        revision=1,
        entry_type="Market",
        qty=Decimal("100"),
        limit_price=None,
    )
    placed = sess.book.place_prepared(short_prep, hedge_action="main_short_open")
    sess.fill_order(placed["order_id"], price="0.10")
    eng = sess.engine.ensure_setup("DOGEUSDT", setup)
    assert eng.accounting is None or eng.accounting.short_qty == 0
    assert not (load_real_session("DOGEUSDT", sid, root=paths["real_exec"]) or {}).get("primary_side") == "short"


def test_scenario_h_safety(s3_env, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    prep = _prep_short(s3_env[0], force_refresh=True)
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
    deny = require_coordinator_write_authorization(
        session_doc={
            "symbol": "DOGEUSDT",
            "live_setup_id": prep["preview"]["live_setup_id"],
            "primary_side": "short",
            "real_session_active": True,
        },
        symbol="DOGEUSDT",
        live_setup_id=prep["preview"]["live_setup_id"],
        action=ACTION_HEDGE_CLOSE_25,
        preview={"primary_side": "short"},
    )
    assert deny.get("authorized") is True or deny.get("reason") != "SHORT_PRIMARY_UNSUPPORTED_PHASE"
    deny_be = require_coordinator_write_authorization(
        session_doc={
            "symbol": "DOGEUSDT",
            "live_setup_id": prep["preview"]["live_setup_id"],
            "primary_side": "short",
            "real_session_active": True,
            "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "hedge_cum_filled_qty": "200"},
            "accounting": {"long_qty": "200", "short_qty": "400"},
        },
        symbol="DOGEUSDT",
        live_setup_id=prep["preview"]["live_setup_id"],
        action="DYNAMIC_BE_EXIT_SYNC",
        preview={"primary_side": "short"},
    )
    # §5.14: DYNAMIC_BE_EXIT_SYNC is coordinator-authorized for SHORT primary
    # (both blocklists aligned); eligibility/direction/safety gates still apply.
    assert deny_be.get("authorized") is True or deny_be.get("reason") != "SHORT_PRIMARY_UNSUPPORTED_PHASE"
    assert int(blocked.get("actual_exchange_writes") or 0) == 0