"""TG57 — WS early-tick field-selective session persist (Short SL / Long TP override authority)."""

from __future__ import annotations

import copy
import json

import pytest

from research_charts.hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta
from research_charts.hlm_live_real_store_v1 import load_real_session, mutate_real_session, persist_real_session_patch, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import (
    _persist_ws_ingest_session_delta,
    _replay_ws_ingest_results_onto_session,
    _snapshot_ws_ingest_owned_fields,
    _ws_ingest_result_row_owned,
)
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP_BASE = "hlm-dogeusdt-baee881d"
_SL_LINK = setup_order_link_id(_SETUP_BASE, "short-sl", generation=1)
_TP_LINK = setup_order_link_id(_SETUP_BASE, "long-tp", generation=1)
_BE = "0.04961"
_OVR_LT = "0.04973"
_OVR_SL = "0.04965"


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
def tg57_env(tmp_path, monkeypatch):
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
        "trade_generation": 59,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "manual_exit_overrides": {},
        "manual_exit_override_meta": {},
        "entry_order_link_generation": 1,
        "order_map": {
            "live-short-sl": {
                "order_link_id": _SL_LINK,
                "order_id": "sl-oid-1",
                "exchange_status": "Untriggered",
            },
            "live-long-tp": {
                "order_link_id": _TP_LINK,
                "order_id": "tp-oid-1",
                "exchange_status": "Untriggered",
            },
        },
        "exit_legs": {
            "long_tp": {
                "leg": "long_tp",
                "confirmed_price": _BE,
                "exchange_confirmed_price": _BE,
                "requested_normalized_price": _BE,
                "confirmation_status": "exchange_confirmed",
                "order_id": "tp-oid-1",
                "native_order_bound": True,
            },
            "short_sl": {
                "leg": "short_sl",
                "confirmed_price": _BE,
                "exchange_confirmed_price": _BE,
                "requested_normalized_price": _BE,
                "confirmation_status": "exchange_confirmed",
                "order_id": "sl-oid-1",
                "native_order_bound": True,
            },
        },
        "applied_exit_revision": "BE-REV",
        "confirmed_position_snapshot": {"position_revision": "583a63564ceba5f87f3e"},
    }


def _ws_amend_row(*, trigger: str, oid: str, link: str, updated_ms: int) -> dict:
    obs = {
        "symbol": _SYM,
        "order_id": oid,
        "order_link_id": link,
        "order_status": "Untriggered",
        "trigger_price": trigger,
        "updated_time_ms": updated_ms,
        "cum_exec_qty": "0",
        "leaves_qty": "100",
    }
    return {
        "symbol": _SYM,
        "ownership": "owned",
        "observation": obs,
        "session_patch": {"ok": True, "amend_applied": True},
        "native_exit_bind": {"bound": False},
    }


def _baseline_whole_doc_persist_wipes_override(tg57_env, leg: str, price: str) -> None:
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    stale_tick = _base_doc()
    save_real_session(stale_tick, root=root)

    def op_mutator(doc: dict) -> None:
        bind_manual_override_meta(doc, leg=leg, price=price)

    mutate_real_session(_SYM, _LIVE, op_mutator, root=root)
    after_op = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after_op.get("manual_exit_overrides", {}).get(leg) == price

    persist_real_session_patch(_SYM, _LIVE, stale_tick, root=root)
    wiped = load_real_session(_SYM, _LIVE, root=root) or {}
    assert wiped.get("manual_exit_overrides", {}).get(leg) in (None, ""), "baseline whole-doc persist must wipe override"


@pytest.mark.parametrize("leg,price", [("short_sl", _OVR_SL), ("long_tp", _OVR_LT)])
def test_tg59_baseline_whole_doc_persist_reproduces_override_loss(tg57_env, leg, price):
    _baseline_whole_doc_persist_wipes_override(tg57_env, leg, price)


def _operator_then_ws_persist(leg: str, price: str, ws_row: dict) -> dict:
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_base_doc(), root=root)

    def op_mutator(doc: dict) -> None:
        bind_manual_override_meta(doc, leg=leg, price=price)
        _prep_exchange_confirmed_override_leg(doc, leg, price)

    mutate_real_session(_SYM, _LIVE, op_mutator, root=root)
    _persist_ws_ingest_session_delta(_SYM, _LIVE, [ws_row])
    return load_real_session(_SYM, _LIVE, root=root) or {}


def test_short_sl_override_survives_ws_ingest_persist(tg57_env):
    row = _ws_amend_row(trigger=_OVR_SL, oid="sl-oid-1", link=_SL_LINK, updated_ms=100)
    after = _operator_then_ws_persist("short_sl", _OVR_SL, row)
    assert after.get("manual_exit_overrides", {}).get("short_sl") == _OVR_SL
    assert after["exit_legs"]["short_sl"]["confirmed_price"] == _OVR_SL


def test_long_tp_override_survives_ws_ingest_persist(tg57_env):
    row = _ws_amend_row(trigger=_OVR_LT, oid="tp-oid-1", link=_TP_LINK, updated_ms=101)
    after = _operator_then_ws_persist("long_tp", _OVR_LT, row)
    assert after.get("manual_exit_overrides", {}).get("long_tp") == _OVR_LT
    assert after["exit_legs"]["long_tp"]["confirmed_price"] == _OVR_LT


def test_sequence_long_tp_then_short_sl_amendments(tg57_env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_base_doc(), root=root)

    def lt(doc: dict) -> None:
        bind_manual_override_meta(doc, leg="long_tp", price=_OVR_LT)
        _prep_exchange_confirmed_override_leg(doc, "long_tp", _OVR_LT)

    def sl(doc: dict) -> None:
        bind_manual_override_meta(doc, leg="short_sl", price=_OVR_SL)
        _prep_exchange_confirmed_override_leg(doc, "short_sl", _OVR_SL)

    mutate_real_session(_SYM, _LIVE, lt, root=root)
    _persist_ws_ingest_session_delta(
        _SYM,
        _LIVE,
        [_ws_amend_row(trigger=_OVR_LT, oid="tp-oid-1", link=_TP_LINK, updated_ms=200)],
    )
    mutate_real_session(_SYM, _LIVE, sl, root=root)
    _persist_ws_ingest_session_delta(
        _SYM,
        _LIVE,
        [_ws_amend_row(trigger=_OVR_SL, oid="sl-oid-1", link=_SL_LINK, updated_ms=201)],
    )
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after["manual_exit_overrides"]["long_tp"] == _OVR_LT
    assert after["manual_exit_overrides"]["short_sl"] == _OVR_SL
    assert after["exit_legs"]["long_tp"]["confirmed_price"] == _OVR_LT
    assert after["exit_legs"]["short_sl"]["confirmed_price"] == _OVR_SL


def test_sequence_short_sl_then_long_tp_amendments(tg57_env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_base_doc(), root=root)

    mutate_real_session(_SYM, _LIVE, lambda d: bind_manual_override_meta(d, leg="short_sl", price=_OVR_SL), root=root)
    _persist_ws_ingest_session_delta(
        _SYM,
        _LIVE,
        [_ws_amend_row(trigger=_OVR_SL, oid="sl-oid-1", link=_SL_LINK, updated_ms=300)],
    )
    mutate_real_session(_SYM, _LIVE, lambda d: bind_manual_override_meta(d, leg="long_tp", price=_OVR_LT), root=root)
    _persist_ws_ingest_session_delta(
        _SYM,
        _LIVE,
        [_ws_amend_row(trigger=_OVR_LT, oid="tp-oid-1", link=_TP_LINK, updated_ms=301)],
    )
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after["manual_exit_overrides"]["short_sl"] == _OVR_SL
    assert after["manual_exit_overrides"]["long_tp"] == _OVR_LT


def test_ws_order_map_amend_evidence_persisted_without_wiping_overrides(tg57_env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    doc = _base_doc()
    save_real_session(doc, root=root)
    mutate_real_session(
        _SYM,
        _LIVE,
        lambda d: bind_manual_override_meta(d, leg="short_sl", price=_OVR_SL),
        root=root,
    )
    disk = load_real_session(_SYM, _LIVE, root=root) or {}
    working = copy.deepcopy(disk)
    row = _ws_amend_row(trigger="0.04950", oid="sl-oid-1", link=_SL_LINK, updated_ms=400)
    _replay_ws_ingest_results_onto_session(working, [row], symbol=_SYM, live_setup_id=_LIVE)
    sl_map = (working.get("order_map") or {}).get("live-short-sl") or {}
    assert sl_map.get("ws_updated_time_ms") == 400
    assert sl_map.get("confirmed_trigger_price") == "0.04950"
    _persist_ws_ingest_session_delta(_SYM, _LIVE, [row])
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after["manual_exit_overrides"]["short_sl"] == _OVR_SL


def test_ws_ingest_result_row_owned_accepts_dict_or_string():
    assert _ws_ingest_result_row_owned({"ownership": "owned"})
    assert _ws_ingest_result_row_owned({"ownership": {"ownership": "owned"}})
    assert not _ws_ingest_result_row_owned({"ownership": "foreign_generation"})


def test_replay_matches_snapshot_delta_keys(tg57_env):
    doc = _base_doc()
    before = _snapshot_ws_ingest_owned_fields(doc)
    after = copy.deepcopy(doc)
    after["order_map"]["live-short-sl"]["ws_updated_time_ms"] = 999
    row = _ws_amend_row(trigger=_BE, oid="sl-oid-1", link=_SL_LINK, updated_ms=999)
    _replay_ws_ingest_results_onto_session(after, [row], symbol=_SYM, live_setup_id=_LIVE)
    assert after["order_map"]["live-short-sl"].get("ws_updated_time_ms") == 999