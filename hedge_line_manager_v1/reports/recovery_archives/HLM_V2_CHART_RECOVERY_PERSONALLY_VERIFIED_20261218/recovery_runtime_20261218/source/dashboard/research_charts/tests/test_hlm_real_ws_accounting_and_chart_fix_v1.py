"""REAL WS accounting + chart fixes — fast/full merge with null positionIdx (isolated)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_execution_merge_v1 import (
    ExecutionMergeBook,
    apply_merged_to_ledger,
    position_idx_for_fill_action,
    raw_to_setup_fill,
    replay_merge_fixture,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_live_preview_sync_v1 import (
    persist_confirmed_hedge_trigger_to_session_preview,
    persist_confirmed_ws_entry_fill,
)
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine


_SETUP = "hlm-dogeusdt-realfix"
_SID = f"{_SETUP}-live"


def _ws_msg(
    *,
    exec_id: str,
    link: str,
    side: str,
    qty: str,
    price: str,
    fast: bool,
    position_idx: int | None = None,
) -> dict:
    row: dict = {
        "symbol": "DOGEUSDT",
        "execId": exec_id,
        "orderId": f"oid-{exec_id[:8]}",
        "orderLinkId": link,
        "side": side,
        "execQty": qty,
        "execPrice": price,
        "execType": "Trade",
        "execTime": "1765125600000",
        "feeCurrency": "USDT",
    }
    if position_idx is not None:
        row["positionIdx"] = position_idx
    topic = "execution.fast.linear" if fast else "execution.linear"
    return {"topic": topic, "type": "snapshot", "data": [row]}


def _prime_registry(monkeypatch, tmp_path) -> None:
    import research_charts.hlm_setup_registry_v1 as reg

    p = reg._registry_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"DOGEUSDT": _SETUP}), encoding="utf-8")


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path / "ud"))
    (tmp_path / "ud").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)
    _prime_registry(monkeypatch, tmp_path)
    yield paths


def test_position_idx_inferred_from_action():
    assert position_idx_for_fill_action(MAIN_LONG_OPEN) == 1
    assert position_idx_for_fill_action(HEDGE_OPEN_50) == 2


def test_fast_then_full_null_position_idx_applies_once(env):
    entry_link = setup_order_link_id(_SETUP, "live-entry", generation=1)
    eid = "4263334f-b6f6-58d0-8b6d-cd19c24958d6"
    msgs = [
        _ws_msg(exec_id=eid, link=entry_link, side="Buy", qty="500", price="0.04897", fast=True, position_idx=None),
        _ws_msg(exec_id=eid, link=entry_link, side="Buy", qty="500", price="0.04897", fast=False, position_idx=None),
        _ws_msg(exec_id=eid, link=entry_link, side="Buy", qty="500", price="0.04897", fast=False, position_idx=None),
    ]
    book, state = replay_merge_fixture(
        msgs,
        hedge_setup_id=_SETUP,
        symbol="DOGEUSDT",
        action_by_exec={eid: MAIN_LONG_OPEN},
    )
    merged = book.merges[eid]
    assert merged.fast_seen and merged.full_seen
    fill = raw_to_setup_fill(merged, hedge_setup_id=_SETUP, action=MAIN_LONG_OPEN, data_source="TEST")
    assert fill is not None
    assert fill.position_idx == 1
    acc = replay_ledger([], hedge_setup_id=_SETUP, symbol="DOGEUSDT", data_source="TEST")
    seen: set[str] = set()
    st = apply_merged_to_ledger(book, merged, state=acc, action=MAIN_LONG_OPEN, seen=seen)
    assert st == "applied"
    assert acc.long_qty == Decimal("500")
    st2 = apply_merged_to_ledger(book, merged, state=acc, action=MAIN_LONG_OPEN, seen=seen)
    assert st2 == "duplicate"


def test_full_then_fast_null_position_idx(env):
    hedge_link = setup_order_link_id(_SETUP, "hedge-open-50", generation=1)
    eid = "eea9bd54-487d-5988-ba03-7d04865b60b9"
    msgs = [
        _ws_msg(exec_id=eid, link=hedge_link, side="Sell", qty="250", price="0.04892", fast=False, position_idx=None),
        _ws_msg(exec_id=eid, link=hedge_link, side="Sell", qty="250", price="0.04892", fast=True, position_idx=None),
    ]
    book = ExecutionMergeBook()
    statuses = []
    for m in msgs:
        statuses.extend(book.ingest_message(m))
    merged = book.merges[eid]
    acc = replay_ledger([], hedge_setup_id=_SETUP, symbol="DOGEUSDT", data_source="TEST")
    seen: set[str] = set()
    r1 = apply_merged_to_ledger(book, merged, state=acc, action=HEDGE_OPEN_50, seen=seen, prefer_full=True)
    assert r1 == "applied"
    assert acc.short_qty == Decimal("250")
    r2 = apply_merged_to_ledger(book, merged, state=acc, action=HEDGE_OPEN_50, seen=seen, prefer_full=True)
    assert r2 == "duplicate"


def test_worker_persists_market_entry_fill_to_canonical_exec_root(env):
    entry_link = setup_order_link_id(_SETUP, "live-entry", generation=1)
    sym, sid = "DOGEUSDT", _SID
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": True,
            "order_map": {LIVE_ENTRY_REF: {"order_link_id": entry_link}},
        },
        root=env["real_exec"],
    )
    save_preview(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "revision": 1,
            "strategy": {"entry_type": "Market", "planned_long_qty": "500"},
            "action_lines": [{"live_line_ref": LIVE_ENTRY_REF, "hedge_action": "main_long_open"}],
        },
        root=env["preview"],
    )
    engine = HlmWorkerEngine()
    engine._require_full = True
    engine.ensure_setup("DOGEUSDT", _SETUP)
    eid = "4263334f-b6f6-58d0-8b6d-cd19c24958d6"
    for m in (
        _ws_msg(exec_id=eid, link=entry_link, side="Buy", qty="500", price="0.04897", fast=True),
        _ws_msg(exec_id=eid, link=entry_link, side="Buy", qty="500", price="0.04897", fast=False),
    ):
        engine.ingest_ws_message(m)
    doc = load_real_session(sym, sid, root=env["real_exec"])
    assert doc.get("entry_fill_price_exchange") == "0.04897"
    assert (doc.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("confirmed_limit_price") == "0.04897"


def test_worker_ingest_real_sequence_long_and_hedge(env):
    entry_link = setup_order_link_id(_SETUP, "live-entry", generation=1)
    hedge_link = setup_order_link_id(_SETUP, "hedge-open-50", generation=1)
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup("DOGEUSDT", _SETUP)
    long_id = "4263334f-b6f6-58d0-8b6d-cd19c24958d6"
    hedge_id = "eea9bd54-487d-5988-ba03-7d04865b60b9"
    seq = [
        _ws_msg(exec_id=long_id, link=entry_link, side="Buy", qty="500", price="0.04897", fast=True),
        _ws_msg(exec_id=long_id, link=entry_link, side="Buy", qty="500", price="0.04897", fast=False),
        _ws_msg(exec_id=hedge_id, link=hedge_link, side="Sell", qty="250", price="0.04892", fast=True),
        _ws_msg(exec_id=hedge_id, link=hedge_link, side="Sell", qty="250", price="0.04892", fast=False),
    ]
    for m in seq:
        engine.ingest_ws_message(m)
    assert st.accounting is not None
    assert st.accounting.long_qty == Decimal("500")
    assert st.accounting.short_qty == Decimal("250")


def test_persist_market_entry_fill_and_overlay(env):
    sym, sid = "DOGEUSDT", _SID
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": True,
            "disabled_line_refs": [LIVE_ENTRY_REF],
            "order_map": {LIVE_ENTRY_REF: {"order_id": "90b680f3"}},
        },
        root=env["real_exec"],
    )
    save_preview(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "revision": 1,
            "strategy": {"entry_type": "Market", "planned_long_qty": "500"},
            "action_lines": [
                {
                    "live_line_ref": LIVE_ENTRY_REF,
                    "hedge_action": "main_long_open",
                    "sim_drawing_id": "sim-entry-1",
                }
            ],
        },
        root=env["preview"],
    )
    out = persist_confirmed_ws_entry_fill(
        symbol=sym,
        live_setup_id=sid,
        fill_price=Decimal("0.04897"),
        order_id="90b680f3",
        preview_root=env["preview"],
        exec_root=env["real_exec"],
    )
    assert out["ok"]
    doc = load_real_session(sym, sid, root=env["real_exec"])
    assert doc["entry_fill_price_exchange"] == "0.04897"
    assert LIVE_ENTRY_REF not in (doc.get("disabled_line_refs") or [])
    ov = build_real_market_entry_fill_overlay(
        symbol=sym,
        setup_id=sid,
        session=doc,
        preview=load_preview(sym, sid, root=env["preview"]),
    )
    assert ov is not None
    assert ov["price"] == pytest.approx(0.04897)


def test_persist_hedge_trigger_amend_syncs_order_map_and_preview(env):
    ref = "ll-hedge-1"
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": _SID,
        "order_map": {
            ref: {
                "order_id": "92249afd",
                "confirmed_trigger_price": "0.04834",
            }
        },
        "hedge_lifecycle_p1hfg": {"hedge_order_id": "92249afd", "hedge_trigger_price": "0.04834"},
    }
    preview = {
        "revision": 2,
        "action_lines": [
            {
                "live_line_ref": ref,
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04834",
            }
        ],
    }
    preview_path = env["preview"]
    save_preview({**preview, "symbol": "DOGEUSDT", "live_setup_id": _SID}, root=preview_path)
    out = persist_confirmed_hedge_trigger_to_session_preview(
        session_doc=session,
        preview=preview,
        live_line_ref=ref,
        trigger_price_exchange="0.04893",
        preview_root=preview_path,
    )
    assert out["ok"]
    assert session["order_map"][ref]["confirmed_trigger_price"] == "0.04893"
    assert session["hedge_lifecycle_p1hfg"]["hedge_trigger_price"] == "0.04893"
    line = preview["action_lines"][0]
    assert line["trigger_price_exchange"] == "0.04893"
    reloaded = load_preview("DOGEUSDT", _SID, root=preview_path)
    assert reloaded["action_lines"][0]["trigger_price_exchange"] == "0.04893"


def test_real_session_persist_merges_entry_fill_order_map(env):
    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

    sym, sid = "DOGEUSDT", _SID
    entry_link = setup_order_link_id(_SETUP, "live-entry", generation=1)
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": True,
            "entry_fill_price_exchange": "0.04897",
            "confirmed_entry_fill_price": "0.04897",
            "order_map": {
                LIVE_ENTRY_REF: {
                    "order_id": "oid-1",
                    "order_link_id": entry_link,
                    "confirmed_limit_price": "0.04897",
                }
            },
        },
        root=env["real_exec"],
    )
    save_preview(
        {"symbol": sym, "live_setup_id": sid, "revision": 1, "strategy": {"entry_type": "Market"}},
        root=env["preview"],
    )
    sess = HlmLiveRealSession.open(sym, sid, preview_root=env["preview"])
    sess._order_map = {LIVE_ENTRY_REF: {"order_id": "oid-1", "order_link_id": entry_link}}
    sess._persist()
    doc = load_real_session(sym, sid, root=env["real_exec"])
    row = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    assert doc.get("entry_fill_price_exchange") == "0.04897"
    assert row.get("confirmed_limit_price") == "0.04897"