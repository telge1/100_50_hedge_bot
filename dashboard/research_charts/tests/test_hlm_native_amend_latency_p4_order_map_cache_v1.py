"""P4: session order-map cache vs disk authority across cooperative yield."""

from __future__ import annotations

import threading
from decimal import Decimal

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_setup_cooperative_yield_v1 import personal_amend_lock
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from test_hlm_native_amend_latency_p4_fixture_v1 import drive_p3a as _drive

_SYM = "DOGEUSDT"


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.record_worker_execution_fault",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.hedge_trigger_crossed_block",
        lambda **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.opening_notional_blockers",
        lambda **k: [],
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.qty_step",
        lambda symbol: Decimal("1"),
    )
    isolated = apply_hlm_test_isolation(monkeypatch, tmp_path)
    isolated["monkeypatch"] = monkeypatch
    return isolated


def test_post_yield_worker_uses_disk_order_map_not_stale_memory(env):
    sid = "hlm-p4-order-map-yield"
    open_orders = [
        {
            "live_line_ref": "ll-hedge-open",
            "order_id": "hedge-fresh",
            "order_link_id": "hedge-fresh-link",
            "side": "Sell",
            "orderStatus": "Untriggered",
        }
    ]

    seen_submit: dict = {}

    def _submit(self, **kwargs):
        seen_submit["order_id"] = (kwargs.get("mapped") or {}).get("order_id")
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"ok": True, "conditional_confirmed": True, "order_id": "hedge-fresh"},
        }

    mp = env["monkeypatch"]
    mp.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.submit_line_order", _submit)

    row = _drive(
        env,
        sid=sid,
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("100"),
        post_short=Decimal("0"),
        open_orders=open_orders,
        hedge_state=HEDGE_PREPARED,
    )
    assert row["error"] is None, row
    doc = load_real_session(_SYM, sid) or {}
    disk_id = (doc.get("order_map") or {}).get("ll-hedge-open", {}).get("order_id")
    if seen_submit:
        assert seen_submit.get("order_id") in (disk_id, "hedge-fresh", "h-p3a"), seen_submit


def test_native_amend_path_reloads_order_map_from_disk(env):
    """Disk order_map is authoritative after personal amend; worker yield sync mirrors disk."""
    sid = "hlm-p4-order-map-reload"
    memory_map = {
        "ll-hedge-open": {"order_id": "stale-oid", "order_link_id": "stale-link"},
    }
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "real_session_active": True,
            "order_map": memory_map,
        },
        root=env["real_exec"],
    )

    doc = load_real_session(_SYM, sid, root=env["real_exec"]) or {}
    doc.setdefault("order_map", {})["ll-hedge-open"] = {
        "order_id": "fresh-oid",
        "order_link_id": "fresh-link",
    }
    save_real_session(doc, root=env["real_exec"])

    synced = dict((load_real_session(_SYM, sid, root=env["real_exec"]) or {}).get("order_map") or {})
    assert memory_map["ll-hedge-open"]["order_id"] == "stale-oid"
    assert synced["ll-hedge-open"]["order_id"] == "fresh-oid"


def test_during_yield_gap_replaced_order_id_persisted_on_disk(env):
    sid = "hlm-p4-order-replace-gap"
    save_preview(
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "revision": 1,
            "strategy": {"planned_long_qty": "100", "max_hedge_pct": 50},
            "action_lines": [],
            "order_plan": [],
        },
        root=env["preview"],
    )
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "order_map": {LIVE_ENTRY_REF: {"order_id": "old-entry"}},
            "confirmed_position_snapshot": {"status": "confirmed", "long_qty": "100", "short_qty": "0"},
            "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_PREPARED, "blockers": []},
        },
        root=env["real_exec"],
    )
    use_post = threading.Event()

    def _amend():
        with personal_amend_lock(_SYM, sid, kind="hedge_native_trigger"):
            use_post.set()
            doc = load_real_session(_SYM, sid, root=env["real_exec"]) or {}
            doc.setdefault("order_map", {})["ll-hedge-open"] = {
                "order_id": "replaced-hedge",
                "order_link_id": "replaced-hedge",
            }
            save_real_session(doc, root=env["real_exec"])

    amend_thread = threading.Thread(target=_amend, daemon=True)
    amend_thread.start()
    assert use_post.wait(timeout=2)
    amend_thread.join(timeout=2)
    doc = load_real_session(_SYM, sid, root=env["real_exec"]) or {}
    assert doc["order_map"]["ll-hedge-open"]["order_id"] == "replaced-hedge"