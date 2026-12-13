"""Close Rest % offset — signed parse, legacy migration, trigger math, execution guard."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import TP_ACTIVE, merge_lifecycle
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_close_rest_offset_v1 import (
    CLOSE_REST_OFFSET_SEMANTICS_LEGACY,
    CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
    close_rest_offset_status,
    close_rest_offset_status_for_preview,
    close_rest_trigger_from_hedge_open,
    effective_close_rest_offset_raw,
    migrate_close_rest_offset_legacy,
    parse_close_rest_offset_percent,
)
from research_charts.hlm_live_close_rest_trigger_v1 import initial_close_rest_trigger
from research_charts.hlm_live_preview_sync_v1 import apply_prepare_strategy_to_preview
from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_REF = Decimal("0.04786")


@pytest.fixture(autouse=True)
def _doge_meta():
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)


def _hedge_fill_lc(**extra):
    base = {
        **merge_lifecycle({}),
        "first_tp_done": True,
        "tp_ack": True,
        "tp_state": TP_ACTIVE,
        "hedge_state": "HEDGE_FILLED",
        "hedge_order_id": "hedge-oid-1",
        "confirmed_hedge_entry_price": "0.04370",
        "confirmed_hedge_entry_order_id": "hedge-oid-1",
        "confirmed_hedge_entry_price_source": "rest_execution_vwap",
        "confirmed_hedge_entry_final": True,
        "confirmed_hedge_entry_trade_generation": 1,
        "confirmed_hedge_entry_live_setup_id": "hlm-doge-live",
    }
    base.update(extra)
    return base


def _close_rest_session_doc(**lc_extra) -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "trade_generation": 1,
        "hedge_close_25_fill_confirmed": True,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "hedge_lifecycle_p1hfg": _hedge_fill_lc(**lc_extra),
    }


@pytest.mark.parametrize(
    ("offset_raw", "expected_trigger"),
    [
        ("-0.5", "0.04762"),
        ("-0.3", "0.04772"),
        ("0", "0.04786"),
        ("0.3", "0.04800"),
        ("0.5", "0.04810"),
        ("+0.5", "0.04810"),
        ("0,3", "0.04800"),
    ],
)
def test_signed_trigger_matrix_04786(offset_raw, expected_trigger):
    calc = close_rest_trigger_from_hedge_open(
        symbol="DOGEUSDT",
        hedge_open_price=_REF,
        offset_raw=offset_raw,
    )
    assert calc["ok"] is True
    assert calc["trigger_price"] == expected_trigger
    assert int(calc["trigger_direction_exchange"]) == 1


def test_parse_positive_unsigned_is_positive():
    p = parse_close_rest_offset_percent("0.3")
    assert p["ok"] is True
    assert p["signed_percent"] == Decimal("0.3")


def test_legacy_unsigned_migrates_to_negative():
    raw, sem, did = migrate_close_rest_offset_legacy("0.3", CLOSE_REST_OFFSET_SEMANTICS_LEGACY)
    assert did is True
    assert raw == "-0.3"
    assert sem == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
    raw2, sem2, did2 = migrate_close_rest_offset_legacy("-0.3", sem)
    assert did2 is False
    assert raw2 == "-0.3"


def test_legacy_plus_preserved():
    raw, _, did = migrate_close_rest_offset_legacy("+0.3", CLOSE_REST_OFFSET_SEMANTICS_LEGACY)
    assert did is True
    assert raw == "0.3"


def test_migration_idempotent_when_v2():
    raw, sem, did = migrate_close_rest_offset_legacy("-0.3", CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2)
    assert did is False
    assert sem == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2


def test_effective_offset_from_strategy_legacy():
    strat = {"close_rest_offset_pct": "0.3", "close_rest_offset_pct_semantics": CLOSE_REST_OFFSET_SEMANTICS_LEGACY}
    effective, meta = effective_close_rest_offset_raw(strat)
    assert effective == "-0.3"
    assert meta["legacy_migrated"] is True


def test_close_rest_status_chart_fallback_when_preview_lines_empty():
    drawing = SimpleNamespace(
        drawing_id="sim-open-1",
        drawing_type="hline",
        price=0.04370,
        metadata={"hedge_action": "hedge_open_50", "trigger_direction": "down", "owner": "HLM_SIM"},
    )
    drawings = MagicMock()
    drawings.get_drawings.return_value = [drawing]
    session = SimpleNamespace(drawings=drawings)
    preview = {
        "symbol": "DOGEUSDT",
        "strategy": {"close_rest_offset_pct": "0.3", "close_rest_offset_pct_semantics": CLOSE_REST_OFFSET_SEMANTICS_LEGACY},
        "action_lines": [],
    }
    st = close_rest_offset_status_for_preview(preview, session=session)
    assert st["ok"] is True
    assert st["trigger_preview"] == "0.04357"


def test_tick_rounding():
    trig = initial_close_rest_trigger(
        symbol="DOGEUSDT",
        confirmed_hedge_entry_price=Decimal("0.043333"),
        offset_pct_raw="-0.3",
    )
    assert Decimal(trig) == Decimal(trig).quantize(Decimal("0.00001"))


def test_invalid_input():
    bad = parse_close_rest_offset_percent("abc")
    assert bad["ok"] is False


def test_missing_offset_not_default():
    miss = parse_close_rest_offset_percent(None)
    assert miss["ok"] is False
    assert miss.get("error") == "close_rest_offset_required"


def test_enrich_prepare_body_restores_reset_preserved_close_rest():
    from research_charts.hlm_live_setup_reset_state_v1 import (
        enrich_live_prepare_body_from_reset_preserves,
        record_setup_reset_state,
    )

    sym = "DOGEUSDT"
    sid = "hlm-dogeusdt-test-live"
    record_setup_reset_state(
        sym,
        sid,
        setup_reset_epoch="epoch-test",
        preserved_preferences={
            "planned_long_qty": "500",
            "close_rest_offset_pct": "0.5",
            "entry_type": "Market",
        },
    )
    out = enrich_live_prepare_body_from_reset_preserves(
        {"symbol": sym, "planned_long_qty": "500", "entry_type": "Market"},
        symbol=sym,
        live_setup_id=sid,
    )
    assert out["close_rest_offset_pct"] == "0.5"


def test_validate_close_rest_operator_config_required():
    from research_charts.hlm_live_entry_preparation_v1 import (
        hedge_auto_placement_allowed,
        validate_close_rest_operator_config,
    )

    preview = {
        "strategy": {"preparation_mode": "full_hedge", "planned_long_qty": "500"},
        "action_lines": [{"live_line_ref": "x", "sim_drawing_id": "d1"}],
    }
    ok, reasons = validate_close_rest_operator_config(preview)
    assert ok is False
    assert "close_rest_offset_required" in reasons
    assert hedge_auto_placement_allowed(preview) is True


def test_validate_preview_doc_requires_close_rest_for_start():
    from research_charts.hlm_live_service_v1 import validate_preview_doc

    preview = {
        "symbol": "DOGEUSDT",
        "status": "PREVIEW",
        "execution_locked": True,
        "live_armed": False,
        "strategy": {"preparation_mode": "full_hedge", "planned_long_qty": "500", "entry_type": "Market"},
        "action_lines": [{"live_line_ref": "x", "sim_drawing_id": "d1"}],
        "sync_state": {"status": "SYNCED"},
    }
    val = validate_preview_doc(preview)
    assert val.get("hedge_valid") is False
    assert "close_rest_offset_required" in (val.get("hedge_reasons") or [])


def test_preview_persist_offset():
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "strategy": {"planned_long_qty": "400", "entry_type": "Limit"},
        "action_lines": [{"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04370"}],
    }
    changed = apply_prepare_strategy_to_preview(
        preview,
        {"planned_long_qty": "400", "entry_type": "Limit", "close_rest_offset_pct": "0.25"},
        session=None,
    )
    assert changed is True
    assert preview["strategy"]["close_rest_offset_pct_semantics"] == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
    st = close_rest_offset_status_for_preview(preview)
    assert st["ok"] is True
    assert Decimal(st["trigger_preview"]) > Decimal("0.04370")


def test_prepare_stamps_signed_v2_for_explicit_positive_09():
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "strategy": {"planned_long_qty": "500", "entry_type": "Market"},
        "action_lines": [
            {"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04806"},
            {"hedge_action": "hedge_close_25", "trigger_price_exchange": "0.04784"},
            {"hedge_action": "re_hedge_50", "trigger_price_exchange": "0.04780"},
        ],
    }
    lines_before = [dict(ln) for ln in preview["action_lines"]]
    apply_prepare_strategy_to_preview(
        preview,
        {"planned_long_qty": "500", "entry_type": "Market", "close_rest_offset_pct": "+0.9"},
        session=None,
    )
    assert preview["strategy"]["close_rest_offset_pct"] == "0.9"
    assert preview["strategy"]["close_rest_offset_pct_semantics"] == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
    st = close_rest_offset_status_for_preview(preview, session=None)
    assert st["trigger_preview"] == "0.04849"
    assert preview["action_lines"] == lines_before
    apply_prepare_strategy_to_preview(
        preview,
        {"planned_long_qty": "500", "entry_type": "Market", "close_rest_offset_pct": "0.9"},
        session=None,
    )
    st2 = close_rest_offset_status_for_preview(preview, session=None)
    assert st2["trigger_preview"] == "0.04849"
    assert preview["strategy"]["close_rest_offset_pct_semantics"] == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2


def test_prepare_negative_09_trigger():
    preview = {
        "symbol": "DOGEUSDT",
        "strategy": {"planned_long_qty": "500"},
        "action_lines": [{"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04806"}],
    }
    apply_prepare_strategy_to_preview(preview, {"close_rest_offset_pct": "-0.9"}, session=None)
    st = close_rest_offset_status_for_preview(preview, session=None)
    assert st["trigger_preview"] == "0.04763"


def test_reset_enrich_restores_close_rest_semantics():
    from research_charts.hlm_live_setup_reset_state_v1 import (
        enrich_live_prepare_body_from_reset_preserves,
        record_setup_reset_state,
    )

    sym = "DOGEUSDT"
    sid = "hlm-dogeusdt-test-live"
    record_setup_reset_state(
        sym,
        sid,
        setup_reset_epoch="epoch-sem",
        preserved_preferences={
            "planned_long_qty": "500",
            "close_rest_offset_pct": "0.9",
            "close_rest_offset_pct_semantics": CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
            "entry_type": "Market",
        },
    )
    out = enrich_live_prepare_body_from_reset_preserves(
        {"symbol": sym, "planned_long_qty": "500", "entry_type": "Market"},
        symbol=sym,
        live_setup_id=sid,
    )
    assert out["close_rest_offset_pct"] == "0.9"
    assert out["close_rest_offset_pct_semantics"] == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2


def test_create_uses_preview_offset_above(monkeypatch):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    snap = SimpleNamespace(
        last_price=Decimal("0.040"),
        mark_price=Decimal("0.040"),
        fresh_last_price=lambda: Decimal("0.040"),
        age_sec=0.0,
        max_age_sec=30.0,
        source="test",
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_execution_v1.fetch_live_price_snapshot",
        lambda _sym: snap,
    )

    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    entry = Decimal("0.04370")
    preview = {"strategy": {"close_rest_offset_pct": "0.2", "close_rest_offset_pct_semantics": CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2}}
    doc = _close_rest_session_doc()
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=entry)
    captured: list[str] = []

    def _submit(prep):
        captured.append(str(prep.get("trigger_price") or prep.get("body", {}).get("triggerPrice") or ""))
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": "cr-1"}}

    process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        accounting=acc,
        executor=MagicMock(),
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        preview=preview,
    )
    expect = close_rest_trigger_from_hedge_open(symbol="DOGEUSDT", hedge_open_price=entry, offset_raw="0.2")["trigger_price"]
    assert captured and captured[0] == expect
    assert Decimal(captured[0]) > entry


def test_manual_amend_not_overwritten_by_offset(monkeypatch):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")

    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    manual_trig = "0.04450"
    doc = _close_rest_session_doc(
        close_rest_manual_trigger=True,
        close_rest_submitted_trigger=manual_trig,
    )
    preview = {
        "strategy": {"close_rest_offset_pct": "0.3", "close_rest_offset_pct_semantics": CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2},
        "action_lines": [{"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04370"}],
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=Decimal("0.04370"))

    def _submit(_prep):
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": "x"}}

    import time as _time_snap

    snap = LivePriceSnapshot(
        symbol="DOGEUSDT",
        last_price=Decimal("0.04200"),
        mark_price=Decimal("0.04200"),
        source="test",
        fetched_at=_time_snap.time(),
        max_age_sec=30.0,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_execution_v1.fetch_live_price_snapshot",
        lambda _sym: snap,
    )
    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        accounting=acc,
        executor=MagicMock(),
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        preview=preview,
        last_price=Decimal("0.04200"),
    )
    assert out.get("skipped") is False
    lc = doc["hedge_lifecycle_p1hfg"]
    assert lc.get("close_rest_submitted_trigger") == manual_trig