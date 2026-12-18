"""P6-WS-4 — direction-neutral authoritative flat reconciliation."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_direction_ws_contract_v1 import SHORT_PRIMARY_WS
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    FLAT_OUTCOME,
    assess_flat_release_eligibility,
    assess_owned_orders_flat_block,
    reconcile_flat_position_lifecycle_session,
    sanitize_obsolete_terminal_metadata_on_active_entry,
)
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    clear_position_authority_store,
    ingest_position_hints,
    ingest_rest_reconcile,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


def _flat_snap(**kw):
    base = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    base.update(kw)
    return base


def _session(**kw):
    base = "hlm-dogeusdt-tg18"
    sid = f"{base}-live"
    link = setup_order_link_id(base, "live-entry", generation=52)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "entry_order_link_generation": 52,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "entry-oid", "order_link_id": link},
            "ll-hedge-1": {"order_id": "hedge-oid", "order_link_id": setup_order_link_id(base, "hedge-open-50", generation=52)},
        },
    }
    sess.update(kw)
    return sess


def _seed_long_authority(sess, *, qty: str = "500") -> dict:
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [{"size": qty, "avgPrice": "0.04711", "positionIdx": 1}], "short": []},
            "positions_read": {"ok": True},
        },
    )
    from research_charts.hlm_position_authority_v1 import read_position_authority_bundle

    pa = read_position_authority_bundle(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
    )
    assert pa is not None
    sess["position_authority"] = pa
    return pa


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    clear_position_authority_store()
    clear_order_authority_store()
    yield
    clear_position_authority_store()
    clear_order_authority_store()


def test_long_active_short_flat_no_retirement(env):
    sess = _session()
    pa = _seed_long_authority(sess, qty="500")
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(),
        position_authority=pa,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out["ok"] is False
    assert out["reason"] in ("position_authority_long_active", "stale_flat_snapshot_conflicts_with_authority", "position_authority_long_unresolved_after_active")


def test_short_active_long_flat_long_primary(env):
    sess = _session()
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": [{"size": "100", "positionIdx": 2}]},
            "positions_read": {"ok": True},
        },
    )
    from research_charts.hlm_position_authority_v1 import read_position_authority_bundle

    pa = read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sess["live_setup_id"], trade_generation=18
    )
    out = assess_flat_release_eligibility(session=sess, exchange_snapshot=_flat_snap(long_qty=0, short_qty=0), position_authority=pa)
    assert out["ok"] is False


def test_short_primary_primary_short_active(env):
    sess = _session(trade_direction="SHORT")
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": [{"size": "200", "positionIdx": 2}]},
            "positions_read": {"ok": True},
        },
    )
    from research_charts.hlm_position_authority_v1 import read_position_authority_bundle

    pa = read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sess["live_setup_id"], trade_generation=18
    )
    assert SHORT_PRIMARY_WS.primary_position_idx == 2
    out = assess_flat_release_eligibility(session=sess, exchange_snapshot=_flat_snap(), position_authority=pa)
    assert out["ok"] is False


def test_accounting_zero_with_active_authority_blocks(env):
    sess = _session()
    pa = _seed_long_authority(sess)
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(),
        position_authority=pa,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out["ok"] is False
    assert "position_authority" in out.get("reason", "") or out["reason"] != "flat_confirmed"


def test_incomplete_snapshot_fails_closed(env):
    sess = _session()
    out = assess_flat_release_eligibility(session=sess, exchange_snapshot={"ok": False})
    assert out["reason"] == "incomplete_exchange_snapshot"


def test_untriggered_hedge_blocks_when_rest_open_orders_empty(env):
    sess = _session()
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-oid",
            "orderLinkId": sess["order_map"]["ll-hedge-1"]["order_link_id"],
            "orderStatus": "Untriggered",
            "cumExecQty": "0",
            "updatedTime": "1700000001000",
            "positionIdx": 2,
        }
    )
    pa = _seed_long_authority(sess, qty="0")
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": []},
            "positions_read": {"ok": True},
        },
    )
    from research_charts.hlm_position_authority_v1 import read_position_authority_bundle

    pa = read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sess["live_setup_id"], trade_generation=18
    )
    owned = assess_owned_orders_flat_block(sess)
    assert owned["ok"] is False
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(open_orders_total=0),
        position_authority=pa,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out["ok"] is False


def test_confirmed_flat_both_legs_allows_release(env):
    sess = _session()
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": []},
            "positions_read": {"ok": True},
        },
    )
    from research_charts.hlm_position_authority_v1 import read_position_authority_bundle

    pa = read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sess["live_setup_id"], trade_generation=18
    )
    assert pa["long_state"] == CONFIRMED_FLAT
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(),
        position_authority=pa,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out["ok"] is True


def test_tg18_false_flat_blocks_generation_advance(env, monkeypatch, tmp_path):
    base = "hlm-dogeusdt-baee881d"
    link = setup_order_link_id(base, "live-entry", generation=52)
    hedge_link = setup_order_link_id(base, "hedge-open-50", generation=52)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{base}-live",
        "trade_generation": 18,
        "entry_order_link_generation": 52,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "ab2332a1-d14a-4ff8-a97e-9d309965803d", "order_link_id": link},
            "ll-hedge-1": {"order_id": "hedge-oid", "order_link_id": hedge_link},
        },
    }
    _seed_long_authority(sess, qty="500")
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-oid",
            "orderLinkId": sess["order_map"]["ll-hedge-1"]["order_link_id"],
            "orderStatus": "Untriggered",
            "cumExecQty": "0",
            "updatedTime": "1700000001000",
        }
    )
    tg_before = sess["trade_generation"]
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        session=sess,
        exchange_snapshot=_flat_snap(),
    )
    assert not out.get("released")
    assert sess["trade_generation"] == tg_before
    assert sess.get("entry_submit_status") != FLAT_RECONCILE_STATUS
    assert LIVE_ENTRY_REF in sess.get("order_map", {})


def test_sanitize_stale_terminal_on_active_entry(env):
    sess = _session(entry_terminal_outcome=FLAT_OUTCOME)
    assert sanitize_obsolete_terminal_metadata_on_active_entry(sess) is True
    assert "entry_terminal_outcome" not in sess


def test_legitimate_flat_after_authority_updates(env):
    sess = _session()
    _seed_long_authority(sess, qty="500")
    ingest_position_hints(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        ws_position_hint={"long_qty": "0", "short_qty": "0", "update_leg": "long", "timestamp": 9999999999},
    )
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        reconcile={"ok": True, "positions": {"long": [], "short": []}, "positions_read": {"ok": True}},
    )
    from research_charts.hlm_position_authority_v1 import read_position_authority_bundle

    pa = read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sess["live_setup_id"], trade_generation=18
    )
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=_flat_snap(),
        position_authority=pa,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out["ok"] is True