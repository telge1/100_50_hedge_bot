"""TG59 — Re-Hedge orderLinkId must include trade-generation (110072 fix)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_live_rehedge_prepare_v1 import prepare_automatic_rehedge
from research_charts.hlm_logical_order_link_v1 import (
    LOGICAL_IDENTITIES_KEY,
    resolve_order_link_generation,
)
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, REHEDGE_ACTIVE, TP_ACTIVE
from research_charts.hlm_live_rehedge_overlay_v1 import build_real_rehedge_overlay
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session, resolve_real_exec_dir
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_LIVE = "hlm-dogeusdt-baee881d-live"
_SYM = "DOGEUSDT"
_TG61_REF = "ll-21641da6406e"
_TG63_REF = "ll-2fdb4fb12145"
_DUP_LINK = "h:bb600d70:830a6c6c"


@pytest.fixture
def tg59_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: "hlm-dogeusdt-baee881d"}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield


def _prep(*, ref: str, revision: int, generation: int) -> str:
    out = prepare_automatic_rehedge(
        symbol=_SYM,
        live_setup_id=_LIVE,
        live_line_ref=ref,
        revision=revision,
        trigger_price="0.04805",
        trigger_direction="down",
        qty=Decimal("125"),
        generation=generation,
    )
    assert out.get("ok")
    return str(out["order_link_id"])


def test_baseline_tg61_tg63_collide_without_trade_generation():
    """Reproduces production duplicate: both trades used implicit generation=1."""
    legacy = hedge_line_order_link_id(_LIVE, _TG61_REF, hedge_action="re_hedge_50")
    assert legacy == hedge_line_order_link_id(_LIVE, _TG63_REF, hedge_action="re_hedge_50")
    assert legacy == _DUP_LINK
    p61 = _prep(ref=_TG61_REF, revision=7, generation=1)
    p63 = _prep(ref=_TG63_REF, revision=23, generation=1)
    assert p61 == p63 == _DUP_LINK


def test_distinct_trade_generations_distinct_links(tg59_env):
    l61 = _prep(ref=_TG61_REF, revision=7, generation=61)
    l63 = _prep(ref=_TG63_REF, revision=23, generation=63)
    assert l61 != l63
    registry: set[str] = set()

    def bybit_create(link: str) -> tuple[int, str]:
        if link in registry:
            return 110072, "OrderLinkedID is duplicate"
        registry.add(link)
        return 0, "OK"

    assert bybit_create(l61) == (0, "OK")
    assert bybit_create(l63) == (0, "OK")


def test_multiple_rehedge_cycles_same_trade_distinct(tg59_env):
    sess0 = {"trade_generation": 63, "entry_order_link_generation": 63, "hedge_lifecycle_p1hfg": {"rehedge_cycle_gen": 0}}
    sess1 = {"trade_generation": 63, "entry_order_link_generation": 63, "hedge_lifecycle_p1hfg": {"rehedge_cycle_gen": 1}}
    g0 = resolve_order_link_generation(sess0, hedge_action="re_hedge_50", live_line_ref="rh-a")
    g1 = resolve_order_link_generation(sess1, hedge_action="re_hedge_50", live_line_ref="rh-b")
    assert g0 != g1
    assert _prep(ref="rh-a", revision=1, generation=g0) != _prep(ref="rh-b", revision=2, generation=g1)


def test_deterministic_identity_reuse_same_intent(tg59_env):
    sess = {
        "trade_generation": 63,
        LOGICAL_IDENTITIES_KEY: {
            "rh-ref": {"order_link_generation": 64, "order_link_id": "preset-link", "hedge_action": "re_hedge_50"},
        },
    }
    gen = resolve_order_link_generation(sess, hedge_action="re_hedge_50", live_line_ref="rh-ref")
    assert gen == 64
    a = _prep(ref="rh-ref", revision=5, generation=gen)
    b = _prep(ref="rh-ref", revision=5, generation=gen)
    assert a == b


def test_restart_reconcile_uses_order_map_generation(tg59_env):
    sess = {
        "trade_generation": 63,
        "order_map": {"rh-ref": {"generation": 70, "order_id": "oid-1"}},
    }
    assert resolve_order_link_generation(sess, hedge_action="re_hedge_50", live_line_ref="rh-ref") == 70


def _session_tg63_shape() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 63,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "order_map": {
            "tp-ref": {"hedge_action": "hedge_close_25", "order_id": "tp-oid", "partial_tp_qty": "125"},
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_cum_filled_qty": "250",
            "hedge_state": HEDGE_FILLED,
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "tp_submitted_qty": "125",
            "tp_order_id": "tp-oid",
        },
    }


def _preview_tg63() -> dict:
    return {
        "action_lines": [
            {
                "live_line_ref": "tp-ref",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04820",
                "trigger_direction": "up",
            },
            {
                "live_line_ref": _TG63_REF,
                "hedge_action": "re_hedge_50",
                "trigger_price_exchange": "0.04805",
                "trigger_direction": "down",
            },
        ]
    }


def test_tg63_flow_simulated_submit_bind_persist_overlay(tg59_env, monkeypatch):
    root = resolve_real_exec_dir()
    doc = _session_tg63_shape()
    prior = _prep(ref=_TG61_REF, revision=7, generation=61)
    registry = {prior}

    captured: list[dict] = []

    def _submit(prep: dict) -> dict:
        link = prep["order_link_id"]
        if link in registry:
            return {"ok": False, "retCode": 110072, "retMsg": "OrderLinkedID is duplicate"}
        registry.add(link)
        captured.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "rh-oid-63"},
            "order_link_id": link,
        }

    acc = SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("250"))
    out = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=doc,
        preview=_preview_tg63(),
        accounting=acc,
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
    )
    assert out.get("skipped") is False
    assert captured
    link = captured[0]["order_link_id"]
    assert link not in {_DUP_LINK}
    assert link.endswith(":g63") or ":g63" in link
    assert doc["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_ACTIVE

    doc["order_map"][_TG63_REF] = {
        "order_id": "rh-oid-63",
        "order_link_id": link,
        "hedge_action": "re_hedge_50",
        "confirmed_trigger_price": "0.04805",
        "rehedge_qty": "125",
        "generation": 63,
    }
    save_real_session(doc, root=root)
    loaded = load_real_session(_SYM, _LIVE, root=root) or {}
    assert loaded["order_map"][_TG63_REF]["order_link_id"] == link

    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    row = build_real_rehedge_overlay(symbol=_SYM, setup_id=_LIVE, session=loaded, preview=_preview_tg63())
    assert row is not None
    assert (row.get("metadata") or {}).get("hlm_exit_kind") == "re_hedge_real"