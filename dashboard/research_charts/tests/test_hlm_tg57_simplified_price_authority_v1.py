"""TG57 simplified price authority — acceptance scenario + persistence races."""

from __future__ import annotations

import copy
import json

import pytest

from research_charts.hlm_live_real_be_exit_overlay_v1 import append_real_be_exit_overlays, confirmed_exit_price
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    bind_manual_override_meta,
    build_real_exit_levels,
    clear_manual_overrides_on_confirmed_fill,
)
from research_charts.hlm_live_real_exit_leg_v1 import merge_exit_leg_into_store
from research_charts.hlm_live_real_exit_status_v1 import enrich_real_exit_status_fields
from research_charts.hlm_live_real_store_v1 import (
    load_real_session,
    mutate_real_session,
    persist_real_session_patch,
    save_real_session,
)
from research_charts.hlm_live_real_worker_bridge_v1 import (
    _CLOSURE_SESSION_OWNED_KEYS,
    _WS_INGEST_SESSION_OWNED_KEYS,
    _persist_owned_session_field_delta,
    _persist_ws_ingest_session_delta,
    _session_owned_field_patch,
    _snapshot_session_owned_fields,
)
from research_charts.hlm_native_exit_order_binding_v1 import patch_exit_leg_from_owned_native_order
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from hlm.persistence.session_patch import SESSION_PATCH_UNSET

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_SL = setup_order_link_id(_BASE, "short-sl", generation=1)
_TP = setup_order_link_id(_BASE, "long-tp", generation=1)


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
def tg57_auth_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield


def _legrow(name: str, px: str, oid: str) -> dict:
    return {
        "leg": name,
        "confirmed_price": px,
        "exchange_confirmed_price": px,
        "requested_normalized_price": px,
        "confirmation_status": "exchange_confirmed",
        "order_id": oid,
        "native_order_bound": True,
    }


def _seed(tg57_auth_env, gen: int = 59) -> None:
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": _LIVE,
            "trade_generation": gen,
            "real_session_active": True,
            "dynamic_exits_armed": True,
            "manual_exit_overrides": {},
            "manual_exit_override_meta": {},
            "entry_order_link_generation": 1,
            "order_map": {
                "live-short-sl": {"order_link_id": _SL, "order_id": "sl-oid"},
                "live-long-tp": {"order_link_id": _TP, "order_id": "tp-oid"},
            },
            "exit_legs": {},
            "confirmed_position_snapshot": {
                "short_qty": "100",
                "long_qty": "100",
                "short_avg": "0.04900",
                "long_avg": "0.04920",
                "status": "confirmed",
            },
        },
        root=resolve_real_exec_dir(),
    )


def _state():
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    d = load_real_session(_SYM, _LIVE, root=resolve_real_exec_dir()) or {}
    legs = d.get("exit_legs") or {}
    return (
        (legs.get("long_tp") or {}).get("confirmed_price"),
        (legs.get("short_sl") or {}).get("confirmed_price"),
        dict(d.get("manual_exit_overrides") or {}),
        d,
    )


def _be_place(px: str) -> None:
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    def m(doc: dict) -> None:
        legs = dict(doc.get("exit_legs") or {})
        merge_exit_leg_into_store(legs, "long_tp", _legrow("long_tp", px, "tp-oid"))
        merge_exit_leg_into_store(legs, "short_sl", _legrow("short_sl", px, "sl-oid"))
        doc["exit_legs"] = legs

    mutate_real_session(_SYM, _LIVE, m, root=resolve_real_exec_dir())


def _drag(leg: str, px: str) -> None:
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    mutate_real_session(
        _SYM,
        _LIVE,
        lambda d: bind_manual_override_meta(d, leg=leg, price=px),
        root=resolve_real_exec_dir(),
    )


def _fill_reset(ids: list[str]) -> None:
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    mutate_real_session(
        _SYM,
        _LIVE,
        lambda d: clear_manual_overrides_on_confirmed_fill(d, applied_execution_ids=ids),
        root=resolve_real_exec_dir(),
    )


def _ws_row(trigger: str, oid: str, link: str, ms: int) -> dict:
    return {
        "symbol": _SYM,
        "ownership": "owned",
        "observation": {
            "symbol": _SYM,
            "order_id": oid,
            "order_link_id": link,
            "order_status": "Untriggered",
            "trigger_price": trigger,
            "updated_time_ms": ms,
            "cum_exec_qty": "0",
            "leaves_qty": "100",
        },
        "session_patch": {"ok": True},
        "native_exit_bind": {"bound": False},
    }


def _chart_tp_sl(doc: dict) -> tuple[str | None, str | None]:
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=doc)
    prices = {}
    for o in overlays:
        kind = (o.get("metadata") or {}).get("hlm_exit_kind")
        if kind in ("long_tp", "short_sl"):
            prices[kind] = str(o.get("price"))
    return prices.get("long_tp"), prices.get("short_sl")


def _panel_tp_sl(doc: dict) -> tuple[str | None, str | None]:
    status = enrich_real_exit_status_fields({}, symbol=_SYM, setup_id=_LIVE, session=doc)
    levels = status.get("exit_levels") or {}
    return levels.get("long_tp_price"), levels.get("short_sl_price")


def test_acceptance_scenario_probe_steps(tg57_auth_env):
    _seed(tg57_auth_env)
    _fill_reset(["fillA"])
    _be_place("0.04941")
    assert _state()[:2] == ("0.04941", "0.04941")
    _drag("long_tp", "0.04951")
    _drag("short_sl", "0.04955")
    assert _state()[:2] == ("0.04951", "0.04955")

    for i in range(100):
        _persist_ws_ingest_session_delta(_SYM, _LIVE, [_ws_row("0.04941", "sl-oid", _SL, 1000 + i)])
        if i % 10 == 0:
            _fill_reset([])
        if i % 25 == 0:
            from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

            mutate_real_session(
                _SYM,
                _LIVE,
                lambda d: patch_exit_leg_from_owned_native_order(
                    d,
                    observation={
                        "order_id": "sl-oid",
                        "trigger_price": "0.04941",
                        "updated_time_ms": 1,
                        "order_status": "Untriggered",
                    },
                    action="short_sl",
                ),
                root=resolve_real_exec_dir(),
            )
    assert _state()[:2] == ("0.04951", "0.04955")

    _fill_reset(["fillB"])
    _be_place("0.04890")
    assert _state()[:2] == ("0.04890", "0.04890")
    assert _state()[2] == {}
    _drag("short_sl", "0.04910")
    assert _state()[:2] == ("0.04890", "0.04910")


def test_qa_race_interleave_survives_ws_persist(tg57_auth_env):
    import research_charts.hlm_live_real_store_v1 as store
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    _seed(tg57_auth_env)
    _be_place("0.04941")
    _drag("long_tp", "0.04951")
    mutate_real_session(
        _SYM,
        _LIVE,
        lambda d: _prep_exchange_confirmed_override_leg(d, "long_tp", "0.04951"),
        root=resolve_real_exec_dir(),
    )
    real_mutate = store.mutate_real_session
    race_injections = {"count": 0}

    def injecting_mutate(sym, sid, mutator, **kw):
        if race_injections["count"] == 0:

            def _race_bind(doc: dict) -> None:
                bind_manual_override_meta(doc, leg="short_sl", price="0.04957")
                _prep_exchange_confirmed_override_leg(doc, "short_sl", "0.04957")

            real_mutate(_SYM, _LIVE, _race_bind, **kw)
            race_injections["count"] += 1
        return real_mutate(sym, sid, mutator, **kw)

    store.mutate_real_session = injecting_mutate
    try:
        _persist_ws_ingest_session_delta(_SYM, _LIVE, [_ws_row("0.04941", "sl-oid", _SL, 2000)])
    finally:
        store.mutate_real_session = real_mutate
    assert race_injections["count"] == 1
    lt, ss, ov, _ = _state()
    assert lt == "0.04951"
    assert ss == "0.04957"
    assert ov.get("short_sl") == "0.04957"


def test_post_fill_owned_diff_preserves_concurrent_drag(tg57_auth_env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    _seed(tg57_auth_env)
    _be_place("0.04941")
    _drag("short_sl", "0.04955")
    doc = load_real_session(_SYM, _LIVE, root=root) or {}
    baseline = _snapshot_session_owned_fields(doc, _WS_INGEST_SESSION_OWNED_KEYS)
    stale_tick_snapshot = copy.deepcopy(doc)
    stale_tick_snapshot["hedge_lifecycle_p1hfg"] = {"hedge_state": "stale_in_memory_only"}
    mutate_real_session(
        _SYM,
        _LIVE,
        lambda d: bind_manual_override_meta(d, leg="long_tp", price="0.04960"),
        root=root,
    )
    worker_view = copy.deepcopy(stale_tick_snapshot)
    worker_view["hedge_lifecycle_p1hfg"] = {"hedge_state": "worker_tick_mutation"}

    _persist_owned_session_field_delta(
        _SYM,
        _LIVE,
        before=baseline,
        after=worker_view,
        keys=_WS_INGEST_SESSION_OWNED_KEYS,
    )
    final = load_real_session(_SYM, _LIVE, root=root) or {}
    assert final["manual_exit_overrides"].get("short_sl") == "0.04955"
    assert final["manual_exit_overrides"].get("long_tp") == "0.04960"
    assert (final.get("hedge_lifecycle_p1hfg") or {}).get("hedge_state") == "worker_tick_mutation"


def test_post_fill_override_unset_on_fill_clear_only(tg57_auth_env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    _seed(tg57_auth_env)
    _drag("long_tp", "0.04951")
    doc = load_real_session(_SYM, _LIVE, root=root) or {}
    baseline = _snapshot_session_owned_fields(doc, _WS_INGEST_SESSION_OWNED_KEYS)
    worker_view = copy.deepcopy(doc)
    worker_view["execution_accounting_pending"] = {"fillB": True}
    _persist_owned_session_field_delta(
        _SYM,
        _LIVE,
        before=baseline,
        after=worker_view,
        keys=_WS_INGEST_SESSION_OWNED_KEYS,
        extra_patch={
            "manual_exit_overrides": SESSION_PATCH_UNSET,
            "manual_exit_override_meta": SESSION_PATCH_UNSET,
        },
    )
    final = load_real_session(_SYM, _LIVE, root=root) or {}
    assert final.get("manual_exit_overrides") is None


def test_closure_unset_pops_without_resurrection(tg57_auth_env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    _seed(tg57_auth_env)
    _be_place("0.04941")
    before = load_real_session(_SYM, _LIVE, root=root) or {}
    after = copy.deepcopy(before)
    after.pop("exit_legs", None)
    after.pop("manual_exit_overrides", None)
    after.pop("manual_exit_override_meta", None)
    after.pop("applied_exit_revision", None)
    snap = _snapshot_session_owned_fields(before, _CLOSURE_SESSION_OWNED_KEYS)
    patch = _session_owned_field_patch(snap, after, _CLOSURE_SESSION_OWNED_KEYS, unset_removed=True)
    persist_real_session_patch(_SYM, _LIVE, patch, root=root)
    d = load_real_session(_SYM, _LIVE, root=root) or {}
    assert "exit_legs" not in d or d.get("exit_legs") is None
    assert d.get("manual_exit_overrides") is None


def test_chart_trading_box_price_equality_dynamic(tg57_auth_env):
    _seed(tg57_auth_env)
    _be_place("0.04941")
    _drag("long_tp", "0.04951")
    _drag("short_sl", "0.04955")
    _, _, _, doc = _state()
    c_lt, c_sl = _chart_tp_sl(doc)
    p_lt, p_sl = _panel_tp_sl(doc)
    assert p_lt == confirmed_exit_price(doc, "long_tp")
    assert p_sl == confirmed_exit_price(doc, "short_sl")
    if c_lt is not None:
        assert c_lt == p_lt
    if c_sl is not None:
        assert c_sl == p_sl

