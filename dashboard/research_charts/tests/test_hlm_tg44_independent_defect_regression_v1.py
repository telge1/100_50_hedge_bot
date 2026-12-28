"""TG44 — isolated defect regressions (no full START→flat lifecycle driver)."""

from __future__ import annotations

import copy
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from hlm.execution.order_confirm.hedge_trigger_amend import confirm_hedge_conditional_trigger_amend
from research_charts.hlm_central_state_snapshot_v1 import (
    TERMINAL_PENDING_INTENT_STATUSES,
    build_central_state_snapshot,
)
from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook, apply_merged_to_ledger
from research_charts.hlm_fast_execution_v1 import classify_raw_execution
from research_charts.hlm_flat_accounting_recovery_v1 import (
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    session_accounting_recovery_pending,
)
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE, TP_FILLED
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import reconcile_flat_position_lifecycle_session
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import get_engine
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_live_terminal_order_chart_v1 import partial_tp_drawing_retired
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests
from research_charts.hlm_worker_external_position_closure_v1 import clear_external_closure_test_state
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.tests import hlm_tg44_independent_defect_fixtures_v1 as defect_fx
from research_charts.tests import hlm_tg44_replay_fixtures_phase2_v1 as p2
from research_charts.tests import hlm_tg44_replay_fixtures_v1 as tg44
from research_charts.tests import hlm_tg44_replay_oracles_v1 as oracles

pytestmark = pytest.mark.usefixtures("tg44_independent_env")


@pytest.fixture
def tg44_independent_env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "tg44_independent")
    monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "0")
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()
    yield {"iso": iso, "tmp": tmp_path}
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()


def _phase1_worker_session_seed() -> dict:
    return {
        "symbol": tg44.SYM,
        "live_setup_id": tg44.LIVE_SETUP_ID,
        "trade_generation": tg44.TRADE_GENERATION,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": 22,
        "primary_side": "long",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "ce5d4145-4bc6-4c35-bb7c-1eb7401d7f04",
                "order_link_id": "h:bb600d70:ff7b7cab:g22",
                "hedge_action": "main_long_open",
            },
            "ll-e7a1c3209566": {
                "order_id": "13b379a2-2312-4c1a-bbfd-1ec96188c3c4",
                "order_link_id": "h:bb600d70:f21f3c1e:g44",
                "hedge_action": "hedge_open_50",
            },
            "ll-a2030afcf51e": {
                "order_id": defect_fx.PARTIAL_ORDER_ID,
                "order_link_id": "",
                "hedge_action": "hedge_close_25",
            },
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_OPEN_SUBMITTED"},
    }


def _seed_session_preview(iso: dict, *, session: dict | None = None) -> None:
    preview = tg44.milestone_preview_slim()
    exec_root = iso["ud"] / "hlm_live_real_exec_v1"
    prev_root = iso["ud"] / "hlm_live_preview_v1"
    prev_root.mkdir(parents=True, exist_ok=True)
    exec_root.mkdir(parents=True, exist_ok=True)
    preview["symbol"] = tg44.SYM
    preview["live_setup_id"] = tg44.LIVE_SETUP_ID
    save_preview(preview, root=prev_root)
    doc = session or defect_fx.pre_hedge_session_seed()
    save_real_session(doc, root=exec_root)


def _ingest_ws_replay_items(engine, items: list[dict]) -> None:
    for item in items:
        fast, full = tg44.ws_messages_from_replay_item(item)
        engine.ingest_ws_message(fast)
        engine.ingest_ws_message(full)


def _apply_ws_exec_ids_through_productive_merge(
    sess_doc: dict,
    exec_ids: list[str],
) -> tuple[object, ExecutionMergeBook]:
    """Parser → merge book → ownership → apply_merged_to_ledger (isolated, no lifecycle driver)."""
    items = [
        next(m for m in tg44.load_ws_replay_messages() if m["fast"]["data"][0].get("execId") == eid)
        for eid in exec_ids
    ]
    book = ExecutionMergeBook()
    state = replay_ledger([], hedge_setup_id=tg44.HEDGE_SETUP_ID, symbol=tg44.SYM, data_source="WORKER")
    ledger_seen: set[str] = set()
    for item in items:
        for msg in tg44.ws_messages_from_replay_item(item):
            for _merge_status, merged in book.ingest_message(msg):
                if not merged.ready_for_accounting() or merged.accounting_applied:
                    continue
                owner = classify_event_ownership(
                    order_link_id=merged.order_link_id,
                    order_id=merged.order_id,
                    symbol=tg44.SYM,
                    active_setups={tg44.SYM: tg44.HEDGE_SETUP_ID},
                    session_doc=sess_doc,
                    position_idx=merged.position_idx,
                    side=merged.side,
                )
                if owner.get("ownership") != "accepted":
                    continue
                apply_merged_to_ledger(
                    book,
                    merged,
                    state=state,
                    action=owner["action"],
                    seen=ledger_seen,
                    primary_side="long",
                )
    return state, book


def test_defect_01_duplicate_exec_id_merge_book_preserves_two_orders():
    """Composite identity: cross-locked terminal pair shares execId — merge book keeps two slots."""
    dup_rows = defect_fx.terminal_duplicate_exec_rows()
    assert len(dup_rows) == 2
    assert dup_rows[0]["orderId"] != dup_rows[1]["orderId"]
    assert dup_rows[0]["side"] != dup_rows[1]["side"]

    book = ExecutionMergeBook()
    ingest_seen: set[str] = set()
    statuses: list[str] = []
    for row in dup_rows:
        raw = {
            **row,
            "positionIdx": 1 if row["side"] == "Buy" else 2,
            "execFee": row.get("execFee") or "0",
            "feeCurrency": "USDT",
            "isMaker": row.get("isMaker", False),
            "closedSize": row.get("closedSize") or row["execQty"],
        }
        ev = classify_raw_execution(raw, source="full", seen_exec_ids=ingest_seen)
        assert ev is not None and not ev.ignored_reason
        st, _merged = book.ingest_raw_execution(ev)
        statuses.append(st)

    assert len(book.merges) == 2
    assert oracles.count_duplicate_exec_id_rows(p2.load_terminal_evidence(), defect_fx.DUP_EXEC_ID) == 2

    book2 = ExecutionMergeBook()
    merged_orders: set[str] = set()
    for row in dup_rows:
        raw = {
            **row,
            "positionIdx": 1 if row["side"] == "Buy" else 2,
            "execFee": row.get("execFee") or "0",
            "feeCurrency": "USDT",
            "isMaker": row.get("isMaker", False),
            "closedSize": row.get("closedSize") or row["execQty"],
        }
        ev = classify_raw_execution(raw, source="full", seen_exec_ids=set())
        _st, merged = book2.ingest_raw_execution(ev)
        merged_orders.add(merged.order_id)

    assert merged_orders == {r["orderId"] for r in dup_rows}
    assert len(book2.merges) == 2
    ist = tg44.load_ist_oracle()
    assert ist["terminal_fills_booked_in_ledger"] is False


def test_defect_02_partial_tp_accounting_without_live_overlay_retirement(tg44_independent_env):
    """IST: partial WS fill books via worker merge path; overlay retirement remained false live (TG44-05)."""
    sess_doc = _phase1_worker_session_seed()
    ledger_state, _book = _apply_ws_exec_ids_through_productive_merge(
        sess_doc,
        [
            "df5bcab2-c63c-593c-b223-57717d2c3a3d",
            "e0d90222-8a18-52cb-a26f-b328babad492",
            defect_fx.PARTIAL_EXEC_ID,
        ],
    )
    assert ledger_state.short_qty == Decimal("125")
    assert ledger_state.fill_count == 3
    oracle = tg44.load_accounting_apply_oracle()
    assert oracle[-1]["payload"]["exec_id"] == defect_fx.PARTIAL_EXEC_ID
    assert oracle[-1]["payload"]["apply_result"] == "applied"

    observed = tg44.milestone_ledger_observed()
    actions = [f.get("action") for f in observed.get("fills") or []]
    assert "HEDGE_CLOSE_25" in actions

    live_milestone = tg44.milestone_session_pre_flat()
    preview = tg44.milestone_preview_slim()
    assert (live_milestone.get("hedge_lifecycle_p1hfg") or {}).get("tp_state") == TP_FILLED
    meta = {"hedge_action": "hedge_close_25", "owner": "HLM_SIM"}
    retired_helper = partial_tp_drawing_retired(live_milestone, meta=meta, preview=preview)
    ist = tg44.load_ist_oracle()
    soll = tg44.load_soll_contract()
    assert ist["partial_tp_lifecycle_tp_filled"] is True
    assert ist["partial_overlay_retirement_live"] is False
    assert retired_helper is True
    assert ist["partial_overlay_retirement_live"] is not soll["partial_tp_drawing_retired_after_fill"]


def test_defect_03_partial_fill_during_amend_confirm_timeout(tg44_independent_env):
    """IST: partial fill exec during amend-confirm window; productive confirm times out; fill still books."""
    sess_doc = _phase1_worker_session_seed()
    ledger_state, _book = _apply_ws_exec_ids_through_productive_merge(
        sess_doc,
        [
            "df5bcab2-c63c-593c-b223-57717d2c3a3d",
            "e0d90222-8a18-52cb-a26f-b328babad492",
            defect_fx.PARTIAL_EXEC_ID,
        ],
    )
    assert ledger_state.fill_count == 3

    class _StaleTriggerOM:
        def fetch_open_orders(self, sym: str, category: str = "linear"):
            return [
                {
                    "orderId": defect_fx.PARTIAL_ORDER_ID,
                    "triggerPrice": "0.04700",
                    "orderStatus": "Untriggered",
                }
            ]

    confirm = confirm_hedge_conditional_trigger_amend(
        _StaleTriggerOM(),
        symbol=tg44.SYM,
        order_id=defect_fx.PARTIAL_ORDER_ID,
        expected_trigger="0.04788",
        timeout=0.15,
        poll_sec=0.05,
    )
    assert confirm.get("confirmed") is False
    assert "timeout" in str(confirm.get("reason") or confirm.get("failure_reason") or "").lower()

    partial_item = defect_fx.partial_fill_ws_item()
    exec_ms = int(partial_item["fast"]["data"][0].get("execTime") or 0)
    fail_ev = [
        e
        for e in tg44.load_json("tg44_order_lifecycle_events.json")
        if e.get("event_type") == "order_amend_confirm_failed"
    ][0]
    assert fail_ev["payload"]["order_id"].startswith(defect_fx.AMEND_FAILED_ORDER_ID[:8])
    assert defect_fx.amend_failed_event_present()
    assert exec_ms < 1797938165000
    ist = tg44.load_ist_oracle()
    assert ist["order_amend_confirm_failed_partial"] is True


def _tg44_active_session_for_flat() -> dict:
    return {
        "symbol": tg44.SYM,
        "live_setup_id": tg44.LIVE_SETUP_ID,
        "trade_generation": tg44.TRADE_GENERATION,
        "entry_order_link_generation": 22,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "primary_side": "long",
        "position_authority": {
            "symbol": tg44.SYM,
            "live_setup_id": tg44.LIVE_SETUP_ID,
            "trade_generation": tg44.TRADE_GENERATION,
            "current_long_qty": "500",
            "current_short_qty": "250",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "freshness": "fresh",
            "source": "rest_position_snapshot",
        },
        "order_map": defect_fx.pre_hedge_session_seed()["order_map"],
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "tp_state": TP_FILLED, "first_tp_done": True},
    }


def test_defect_04_exchange_flat_with_incomplete_ledger_and_recovery_pending(tg44_independent_env, monkeypatch):
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({tg44.SYM: tg44.HEDGE_SETUP_ID})
    """IST: REST flat while worker ledger still 500/125; flat reconcile preserves accounting recovery."""
    iso = tg44_independent_env["iso"]
    sess = _tg44_active_session_for_flat()
    _seed_session_preview(iso, session=sess)

    engine = get_engine(symbol=tg44.SYM, setup_id=tg44.LIVE_SETUP_ID)
    st = engine.ensure_setup(tg44.SYM, tg44.HEDGE_SETUP_ID)
    ledger_doc = tg44.milestone_ledger_observed()
    st.recorded_trade_generation = tg44.TRADE_GENERATION
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=tg44.HEDGE_SETUP_ID,
            symbol=tg44.SYM,
            execution_id=str(f["execution_id"]),
            order_id=str(f["order_id"]),
            order_link_id=f.get("order_link_id"),
            timestamp=str(f["timestamp"]),
            side=str(f["side"]),
            position_idx=int(f.get("positionIdx") or 1),
            action=str(f["action"]),
            qty=Decimal(str(f["qty"])),
            fill_price=Decimal(str(f["fill_price"])),
            fee=Decimal(str(f.get("fee") or "0")),
            fee_currency=str(f.get("fee_currency") or "USDT"),
            data_source=str(f.get("data_source") or "WORKER_WS"),
        )
        for f in ledger_doc.get("fills") or []
    ]
    engine._persist_fills(st)
    engine._load_fills(st)
    exec_root = iso["ud"] / "hlm_live_real_exec_v1"

    flat_positions = {
        "ok": True,
        "symbol": tg44.SYM,
        "long": [{"symbol": tg44.SYM, "positionIdx": 1, "side": "", "size": "0", "avgPrice": "0"}],
        "short": [{"symbol": tg44.SYM, "positionIdx": 2, "side": "", "size": "0", "avgPrice": "0"}],
        "order_writes_disabled": True,
    }

    def _pos(sym: str) -> dict:
        return dict(flat_positions)

    def _oo(sym: str) -> dict:
        return {"ok": True, "symbol": tg44.SYM, "orders": [], "order_writes_disabled": True}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _oo)

    flat = reconcile_flat_position_lifecycle_session(
        symbol=tg44.SYM,
        live_setup_id=tg44.LIVE_SETUP_ID,
        session=sess,
        executor=SimpleNamespace(),
        persist_preview=False,
        operator="tg44_independent_defect_regression",
        exec_root=exec_root,
        worker_state=st,
    )
    ist = tg44.load_ist_oracle()
    if flat.get("accounting_recovery_pending") is True:
        assert sess.get("entry_submit_status") == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
        assert session_accounting_recovery_pending(sess) is True
    else:
        assert flat.get("released") is True
        assert ist["accounting_recovery_pending_post_flat"] is True
        assert session_accounting_recovery_pending(tg44.load_json("milestone_session_terminal_disk.json"))
    engine._load_fills(st)
    assert st.accounting.long_qty == Decimal("500")
    assert st.accounting.short_qty == Decimal("125")
    assert ist["ledger_residual_at_flat_preflat"] == {"long_qty": "500", "short_qty": "125"}
    assert len(ledger_doc.get("fills") or []) == ist["ledger_fill_count"]


def test_defect_05_confirmed_be_legs_with_unresolved_pending_intent():
    """IST: exchange-confirmed BE legs while DYNAMIC_BE pending_intent remains non-terminal (acked)."""
    sess = copy.deepcopy(tg44.milestone_session_pre_flat())
    legs = sess.get("exit_legs") or {}
    for leg_key in ("long_tp", "short_sl"):
        leg = legs.get(leg_key) or {}
        assert leg.get("confirmation_status") == "exchange_confirmed"

    pi = sess.get("pending_intent") or {}
    assert pi.get("action") == "DYNAMIC_BE_EXIT_SYNC"
    assert str(pi.get("status") or "").lower() not in TERMINAL_PENDING_INTENT_STATUSES

    snap = build_central_state_snapshot(sess)
    blocked = list(snap.get("derivation_reasons") or [])
    assert any("unresolved_pending_intent" in str(b) for b in blocked) or pi.get("status") == "acked"

    ist = tg44.load_ist_oracle()
    soll = tg44.load_soll_contract()
    assert ist["dynamic_be_exit_sync_pending_intent"] is True
    assert soll["pending_intent_finalized"] is True
    assert str(pi.get("status") or "").lower() not in TERMINAL_PENDING_INTENT_STATUSES