"""TG56 — stale worker persist + exit-leg rebuild preservation (TG57 sequence)."""

from __future__ import annotations

import copy
import json
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta
from research_charts.hlm_live_real_exit_leg_v1 import merge_worker_exit_legs
from research_charts.hlm_live_real_store_v1 import load_real_session, mutate_real_session, persist_real_session_patch, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import (
    _snapshot_worker_owned_session_fields,
    _worker_owned_session_patch,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_BE = "0.04961"
_OVR = "0.04973"


def _prep_exchange_confirmed_override_leg(doc: dict, leg: str, price: str) -> None:
    legs = dict(doc.get("exit_legs") or {})
    leg_row = dict(legs.get(leg) or {})
    leg_row["exchange_confirmed_price"] = price
    leg_row["confirmed_price"] = price
    leg_row["confirmation_status"] = "exchange_confirmed"
    leg_row["sync_status"] = "Active"
    leg_row["ws_confirmed"] = True
    legs[leg] = leg_row
    doc["exit_legs"] = legs


@pytest.fixture
def tg56_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: "hlm-dogeusdt-baee881d"}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield


def _base_doc() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 57,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "manual_exit_overrides": {"short_sl": _OVR},
        "manual_exit_override_meta": {"short_sl": {"price": _OVR}},
        "exit_legs": {
            "long_tp": {
                "leg": "long_tp",
                "confirmed_price": _BE,
                "exchange_confirmed_price": _BE,
                "requested_normalized_price": _BE,
                "confirmation_status": "exchange_confirmed",
            },
            "short_sl": {
                "leg": "short_sl",
                "confirmed_price": _BE,
                "exchange_confirmed_price": _BE,
                "requested_normalized_price": _OVR,
                "confirmation_status": "exchange_confirmed",
            },
        },
        "applied_exit_revision": "BE-REV",
        "confirmed_position_snapshot": {"position_revision": "583a63564ceba5f87f3e"},
    }


def test_tg57_stale_worker_persist_preserves_operator_fields(tg56_env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_base_doc(), root=root)
    worker_sess = load_real_session(_SYM, _LIVE, root=root) or {}

    def op_mutator(doc: dict) -> None:
        bind_manual_override_meta(doc, leg="long_tp", price=_OVR)
        _prep_exchange_confirmed_override_leg(doc, "long_tp", _OVR)

    mutate_real_session(_SYM, _LIVE, op_mutator, root=root)
    after_op = load_real_session(_SYM, _LIVE, root=root) or {}

    before = _snapshot_worker_owned_session_fields(worker_sess)
    worker_sess = dict(worker_sess)
    worker_sess["hedge_lifecycle_p1hfg"] = {"hedge_state": "post_coord"}
    patch = _worker_owned_session_patch(before, worker_sess)
    assert patch == {"hedge_lifecycle_p1hfg": {"hedge_state": "post_coord"}}
    persist_real_session_patch(_SYM, _LIVE, patch, root=root)

    after_worker = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after_worker.get("manual_exit_overrides", {}).get("long_tp") == _OVR
    assert after_op["exit_legs"]["long_tp"]["confirmed_price"] == _OVR
    assert after_worker["exit_legs"]["long_tp"]["confirmed_price"] == _OVR


def test_zero_write_rebuild_preserves_override_confirmed_prices(tg56_env):
    doc = _base_doc()
    doc["manual_exit_overrides"] = {"long_tp": _OVR, "short_sl": _OVR}
    doc["exit_legs"]["long_tp"]["confirmed_price"] = _OVR
    doc["exit_legs"]["long_tp"]["exchange_confirmed_price"] = _OVR
    exit_sync = {
        "skipped": False,
        "sync_plan": {"legs": {}},
        "legs": {
            "short_sl": {
                "prepare": {"body": {"stopLoss": _OVR}},
                "submit": {
                    "ok": False,
                    "exchange_success": False,
                    "ret_code": 34040,
                    "ret_msg": "not modified",
                    "actual_exchange_writes": 0,
                },
            },
            "long_tp": {"unchanged": True, "confirmed_price": _BE},
        },
    }
    merged = merge_worker_exit_legs(
        copy.deepcopy(doc["exit_legs"]),
        exit_sync,
        symbol=_SYM,
        session_doc=doc,
        accounting=None,
        exit_levels={"long_tp_price": None, "short_sl_price": _OVR, "exit_phase": "dynamic"},
        composite_exit_revision="BE-REV",
        executor=None,
    )
    assert merged["short_sl"]["confirmed_price"] == _OVR
    assert merged["long_tp"]["confirmed_price"] == _OVR
    assert doc["manual_exit_overrides"]["long_tp"] == _OVR


def test_superseded_override_not_promoted_without_matching_request(tg56_env):
    """New operator price during persist must not resurrect old override as confirmed."""
    from research_charts.hlm_live_real_exit_leg_v1 import build_exit_leg_record

    session = _base_doc()
    session["manual_exit_overrides"] = {"long_tp": _OVR}
    prev = session["exit_legs"]["long_tp"]
    row = build_exit_leg_record(
        leg="long_tp",
        symbol=_SYM,
        session_doc=session,
        prep={},
        submit=None,
        existing=prev,
        want_price="0.04980",
        executor=MagicMock(),
    )
    assert row.get("confirmed_price") == _BE


def test_tg55_operator_bind_still_updates_confirmed_on_stale_rest(tg56_env, monkeypatch):
    from research_charts.hlm_live_be_exit_operator_persist_v1 import _persist_operator_exit_leg_session
    from research_charts.hlm_live_real_exit_status_v1 import enrich_real_exit_status_fields
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_leg_v1.reconcile_trading_stop_price",
        lambda _ex, *, symbol, leg, requested: ("0.04961", "exchange_confirmed", {}),
    )
    root = resolve_real_exec_dir()
    save_real_session(_base_doc(), root=root)
    out = _persist_operator_exit_leg_session(
        _SYM,
        _LIVE,
        leg="long_tp",
        leg_row={},
        confirmed_price=_OVR,
        applied_exit_revision=None,
        exec_root=root,
        out_submit={"ok": True, "exchange_success": True, "confirm": {"ok": True}},
        executor=MagicMock(),
    )
    assert out.get("ok")
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    status = enrich_real_exit_status_fields({}, symbol=_SYM, setup_id=_LIVE, session=after)
    assert status["exit_levels"]["long_tp_price"] == _OVR