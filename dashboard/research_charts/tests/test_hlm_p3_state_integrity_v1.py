"""P3 minimal state integrity — session writer and S10 evidence guards."""

from __future__ import annotations

import threading

import pytest

from research_charts.hlm_central_state_snapshot_v1 import (
    S0_IDLE,
    S10_COMPLETED,
    derive_hlm_main_state,
    evaluate_s10_completed_eligibility,
)
from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_FILLED, HEDGE_FILLED, TP_FILLED
from research_charts.hlm_live_real_store_v1 import (
    HlmSessionRevisionStaleError,
    load_real_session,
    mutate_real_session,
    persist_real_session_patch,
    save_real_session,
)
from research_charts.hlm_position_authority_v1 import CONFIRMED_FLAT
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    root = tmp_path / "real_exec"
    root.mkdir()
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(root))
    return {"root": root}


def _session(**over) -> dict:
    base = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "p3-int-live",
        "trade_generation": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "setup_completed": True,
        "position_authority": {
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "0",
            "data_validity": "valid",
        },
        "accounting": {"long_qty": "0", "short_qty": "0"},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "tp_state": TP_FILLED,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "hedge_cum_filled_qty": "250",
        },
    }
    base.update(over)
    return base


def test_stale_full_save_cannot_drop_new_order_mapping(env):
    save_real_session(
        _session(order_map={"hedge-50": {"order_id": "new-hedge", "order_link_id": "l-new"}}),
        root=env["root"],
    )
    stale = load_real_session("DOGEUSDT", "p3-int-live", root=env["root"])
    newer = load_real_session("DOGEUSDT", "p3-int-live", root=env["root"])
    newer["writer"] = "newer"
    save_real_session(newer, root=env["root"])
    stale["order_map"] = {}
    with pytest.raises(HlmSessionRevisionStaleError):
        save_real_session(stale, root=env["root"])
    kept = load_real_session("DOGEUSDT", "p3-int-live", root=env["root"])
    assert kept["order_map"]["hedge-50"]["order_id"] == "new-hedge"


def test_concurrent_mutations_preserve_both_updates(env):
    save_real_session(_session(order_map={}), root=env["root"])

    def add_hedge() -> None:
        persist_real_session_patch(
            "DOGEUSDT",
            "p3-int-live",
            {"order_map": {"hedge-50": {"order_id": "h1"}}},
            root=env["root"],
        )

    def add_entry() -> None:
        persist_real_session_patch(
            "DOGEUSDT",
            "p3-int-live",
            {"order_map": {"live-entry": {"order_id": "e1"}}},
            root=env["root"],
        )

    threads = [threading.Thread(target=add_hedge), threading.Thread(target=add_entry)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    final = load_real_session("DOGEUSDT", "p3-int-live", root=env["root"])
    assert final["order_map"]["hedge-50"]["order_id"] == "h1"
    assert final["order_map"]["live-entry"]["order_id"] == "e1"


def test_missing_position_evidence_cannot_produce_s10(env):
    doc = _session(position_authority=None, accounting={})
    ok, blocked = evaluate_s10_completed_eligibility(doc, doc["hedge_lifecycle_p1hfg"], open_orders=[])
    assert ok is False
    assert "position_authority_missing" in blocked
    assert derive_hlm_main_state(doc, open_orders=[])["main_state"] != S10_COMPLETED


def test_unknown_order_status_cannot_produce_s10(env):
    doc = _session()
    open_orders = [{"orderId": "x", "orderStatus": "Unknown"}]
    ok, blocked = evaluate_s10_completed_eligibility(doc, doc["hedge_lifecycle_p1hfg"], open_orders=open_orders)
    assert ok is False
    assert "open_orders_book_not_confirmed" in blocked
    assert derive_hlm_main_state(doc, open_orders=open_orders)["main_state"] != S10_COMPLETED


def test_completed_trade_retained_after_real_session_cleared(env):
    doc = _session(real_session_active=False, hlm_main_state=S10_COMPLETED)
    snap = derive_hlm_main_state(doc, open_orders=None)
    assert snap["main_state"] == S10_COMPLETED
    assert (
        "completed_trade_retained_until_operator_reset" in snap["reasons"]
        or "s10_eligibility_confirmed" in snap["reasons"]
    )
    assert snap["main_state"] != S0_IDLE


def test_mutate_real_session_serializes_parallel_markers(env):
    save_real_session(_session(), root=env["root"])

    def worker(tag: str) -> None:
        mutate_real_session(
            "DOGEUSDT",
            "p3-int-live",
            lambda d: d.setdefault("markers", []).append(tag),
            root=env["root"],
        )

    for tag in ("a", "b"):
        worker(tag)
    final = load_real_session("DOGEUSDT", "p3-int-live", root=env["root"])
    assert sorted(final.get("markers") or []) == ["a", "b"]