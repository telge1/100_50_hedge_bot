"""tg20 — Position Authority independent of ledger publication."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_position_authority_integration_v1 import (
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_hints,
    update_position_authority_from_reconcile,
)
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_position_hints
from research_charts.hlm_live_real_projection_v1 import build_canonical_real_projection
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def _tg20_session() -> dict:
    prod = Path(
        "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data"
        "/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
    )
    if prod.is_file():
        s = json.loads(prod.read_text(encoding="utf-8"))
    else:
        s = {"symbol": _SYM, "live_setup_id": _LIVE, "trade_generation": 20, "real_session_active": True}
    s.setdefault(
        "confirmed_position_snapshot",
        {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "long_qty": "500",
            "short_qty": "250",
            "ledger_revision": "frozen",
        },
    )
    s["position_authority"] = {
        "symbol": _SYM,
        "current_long_qty": "500",
        "current_short_qty": "250",
        "freshness": "fresh",
    }
    return s


def _rest_reconcile_short_125() -> dict:
    return {
        "ok": True,
        "positions": [
            {
                "symbol": _SYM,
                "positionIdx": 1,
                "size": "500",
                "avgPrice": "0.04768",
                "side": "Buy",
            },
            {
                "symbol": _SYM,
                "positionIdx": 2,
                "size": "125",
                "avgPrice": "0.04768",
                "side": "Sell",
            },
        ],
        "positions_read": {
            "ok": True,
            "transport_status": "success",
            "data_validity": "valid",
            "observation_timestamp": 1797068143.134,
            "received_timestamp": 1797068143.134,
        },
    }


def test_tg20_rest_125_persists_with_ledger_250_mismatch(env):
    session = _tg20_session()
    acct = accounting_hint_from_values(long_qty=Decimal("500"), short_qty=Decimal("250"))
    norm, bundle = update_position_authority_from_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=20,
        reconcile=_rest_reconcile_short_125(),
        accounting=acct,
    )
    assert norm["ok"]
    assert bundle["current_short_qty"] == "125"
    assert "accounting_short_mismatch" in (bundle.get("conflicts") or [])
    apply_authoritative_position_authority_to_session(session, bundle, accounting=acct)
    disc = session.get("accounting_position_discrepancy") or {}
    assert disc.get("exchange_short_qty") == "125"
    assert disc.get("accounting_short_qty") == "250"
    assert session["confirmed_position_snapshot"]["short_qty"] == "250"
    proj = build_canonical_real_projection(session, symbol=_SYM)
    assert proj["physical_short"]["quantity"] == "125"


def test_accounting_hint_cannot_revert_rest_confirmed_short_125(env):
    acct = accounting_hint_from_values(long_qty=Decimal("500"), short_qty=Decimal("250"))
    update_position_authority_from_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=20,
        reconcile=_rest_reconcile_short_125(),
        accounting=acct,
    )
    stale_hint = {
        "long_qty": "500",
        "short_qty": "250",
        "source": "confirmed_position_snapshot",
    }
    bundle = ingest_position_hints(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=20,
        accounting=acct,
        ws_position_hint=stale_hint,
    )
    assert bundle["current_short_qty"] == "125"
    assert "hint_qty_ignored_rest_confirmed" in (bundle.get("conflicts") or [])


def test_exchange_flat_without_ledger_closure(env):
    session = _tg20_session()
    flat_rec = {
        "ok": True,
        "positions": [
            {"symbol": _SYM, "positionIdx": 1, "size": "0", "avgPrice": "0", "side": "Buy"},
            {"symbol": _SYM, "positionIdx": 2, "size": "0", "avgPrice": "0", "side": "Sell"},
        ],
        "positions_read": {"ok": True, "transport_status": "success", "data_validity": "valid"},
    }
    acct = accounting_hint_from_values(long_qty=Decimal("500"), short_qty=Decimal("250"))
    _norm, bundle = update_position_authority_from_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=20,
        reconcile=flat_rec,
        accounting=acct,
    )
    apply_authoritative_position_authority_to_session(session, bundle, accounting=acct)
    assert bundle["short_state"] == "CONFIRMED_FLAT"
    assert session["confirmed_position_snapshot"]["short_qty"] == "250"


def test_stale_trade_generation_order_binding_rejected(env):
    sess = _tg20_session()
    sess["logical_order_identities"] = {
        "ll-22765e4135a5": {
            "trade_generation": 19,
            "hedge_action": "hedge_close_25",
            "order_link_id": "h:old",
        }
    }
    owner = classify_event_ownership(
        order_link_id="",
        order_id="8b935c01-7b0f-4b95-9262-50711a4c3cb4",
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=2,
        side="Buy",
    )
    assert owner["ownership"] == "quarantine"
    assert owner["reason"] == "stale_order_id_trade_generation"


def test_current_generation_partial_tp_still_accepted(env):
    sess = _tg20_session()
    owner = classify_event_ownership(
        order_link_id="",
        order_id="8b935c01-7b0f-4b95-9262-50711a4c3cb4",
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=2,
        side="Buy",
    )
    assert owner["ownership"] == "accepted"
    assert owner["action"] == "HEDGE_CLOSE_25"