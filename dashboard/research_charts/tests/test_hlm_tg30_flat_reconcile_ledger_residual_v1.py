"""TG30 — flat reconcile defers release when exchange flat but ledger has residual qty."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_flat_accounting_recovery_v1 import FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_order_authority_v1 import clear_order_authority_store
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_CLOSE, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests
from research_charts.hlm_worker_external_position_closure_v1 import (
    EXTERNAL_CLOSURE_DATA_SOURCE,
    clear_external_closure_test_state,
    recover_attributed_external_position_closures,
)

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TG = 30

_ENTRY_OID = "6c345ac5-8901-418b-b8f2-235601b7b783"
_ENTRY_LINK = "h:bb600d70:1de5c1b1:g15"
_HEDGE_OID = "ff2fd9f4-d534-4b01-a1d2-5856325aeddc"
_HEDGE_LINK = "h:bb600d70:5498bb75:g30"
_SHORT_CLOSE_OID = "47ed4f68-490c-4882-9874-ec9dd94452f7"
_SHORT_CLOSE_EXEC = "f5c1d332-64d1-5bfe-8016-43b7ffb0cee8"
_LONG_CLOSE_OID = "35024e70-0dcb-4815-9056-da127b7a5507"
_LONG_CLOSE_EXEC = "3befd6f9-543b-52a1-8e34-f7251b6ffe37"


def _flat_snap():
    return {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "setup_open_orders": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }


def _seed_flat_authority(sess: dict) -> None:
    ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": []},
            "positions_read": {"ok": True},
        },
    )


def _tg30_session(**kw) -> dict:
    sess = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "entry_order_link_generation": 15,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": _ENTRY_OID,
                "order_link_id": _ENTRY_LINK,
                "confirmed_limit_price": "0.04936",
            },
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_FILLED", "first_tp_done": True},
    }
    sess.update(kw)
    return sess


def _seed_tg30_open_ledger(st: object) -> None:
    st.recorded_trade_generation = _TG
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="cd0492c8-0498-544a-b8c2-e31c78becb44",
            order_id=_ENTRY_OID,
            order_link_id=_ENTRY_LINK,
            timestamp="1797786067703",
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=Decimal("500"),
            fill_price=Decimal("0.04936"),
            fee=Decimal("0.013574"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="ad463f90-a023-58a6-91d5-a044f8d849be",
            order_id=_HEDGE_OID,
            order_link_id=_HEDGE_LINK,
            timestamp="1797786225168",
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=Decimal("250"),
            fill_price=Decimal("0.04945"),
            fee=Decimal("0.00679938"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
    ]
    st.accounting = replay_ledger(st.fills, hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
    assert st.accounting.long_qty == Decimal("500")
    assert st.accounting.short_qty == Decimal("250")


def _tg30_close_attributions() -> list[dict]:
    return [
        {
            "trade_generation": _TG,
            "order_id": _SHORT_CLOSE_OID,
            "exec_id": _SHORT_CLOSE_EXEC,
            "position_idx": 2,
            "classification": "native_position_stop_historical",
            "operator": "tg30_test_attribution",
        },
        {
            "trade_generation": _TG,
            "order_id": _LONG_CLOSE_OID,
            "exec_id": _LONG_CLOSE_EXEC,
            "position_idx": 1,
            "classification": "native_position_stop_historical",
            "operator": "tg30_test_attribution",
        },
    ]


def _fake_om_tg30_closes():
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "execId": _SHORT_CLOSE_EXEC,
            "orderId": _SHORT_CLOSE_OID,
            "execType": "Trade",
            "execQty": "250",
            "execPrice": "0.04944",
            "execFee": "0.006798",
            "feeCurrency": "USDT",
            "side": "Buy",
            "createType": "CreateByStopLoss",
            "stopOrderType": "StopLoss",
            "execTime": "1797786254212",
            "closedSize": "250",
        }
    )
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "execId": _LONG_CLOSE_EXEC,
            "orderId": _LONG_CLOSE_OID,
            "execType": "Trade",
            "execQty": "500",
            "execPrice": "0.04938",
            "execFee": "0.0135795",
            "feeCurrency": "USDT",
            "side": "Sell",
            "createType": "CreateByClosing",
            "execTime": "1797786367816",
            "closedSize": "500",
        }
    )
    return om


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    clear_position_authority_store()
    clear_order_authority_store()
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()
    yield iso
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()


def test_tg30_exchange_flat_ledger_500_250_deferred_pending(env, tmp_path, monkeypatch):
    """Operator-approved (TG46 symbol-based flat): exchange 0/0 releases with archived ledger residual."""
    sess = _tg30_session()
    _seed_flat_authority(sess)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_tg30_open_ledger(st)
    engine._persist_fills(st)
    exec_root = tmp_path / "exec"
    exec_root.mkdir(parents=True, exist_ok=True)
    tg_before = sess["trade_generation"]
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        worker_accounting={"long_qty": "500", "short_qty": "250"},
        exec_root=exec_root,
        persist_preview=False,
    )
    assert out.get("released")
    assert out.get("mode") == "symbol_based_flat_release_with_ledger_residual_archived"
    assert not out.get("accounting_recovery_pending")
    assert sess["trade_generation"] == tg_before + 1
    assert sess["entry_submit_status"] == FLAT_RECONCILE_STATUS
    assert sess.get("historical_accounting_incomplete") is True
    assert out.get("remaining_deficits_archived")
    reloaded = engine.ensure_setup(_SYM, _SETUP)
    engine._load_fills(reloaded)
    assert reloaded.accounting.long_qty == Decimal("0")
    assert len(reloaded.fills) == 0


def test_tg30_attributed_closes_recover_then_flat_retirement(env, tmp_path, monkeypatch):
    sess = _tg30_session(attributed_external_closures=_tg30_close_attributions())
    _seed_flat_authority(sess)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_tg30_open_ledger(st)
    engine._persist_fills(st)
    ex = SimpleNamespace(_om_or_load=lambda: _fake_om_tg30_closes())
    exec_root = tmp_path / "exec"
    exec_root.mkdir(parents=True, exist_ok=True)
    tg_before = sess["trade_generation"]
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        executor=ex,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        worker_accounting={"long_qty": "500", "short_qty": "250"},
        exec_root=exec_root,
        persist_preview=False,
    )
    assert out.get("released")
    assert not out.get("accounting_recovery_pending")
    assert sess["trade_generation"] == tg_before + 1
    assert sess["entry_submit_status"] == FLAT_RECONCILE_STATUS
    assert st.accounting.long_qty == Decimal("0")
    assert st.accounting.short_qty == Decimal("0")
    ext = [f for f in st.fills if getattr(f, "data_source", "") == EXTERNAL_CLOSURE_DATA_SOURCE]
    assert len(ext) == 2


def test_tg30_external_recovery_no_duplicate_fills(env, monkeypatch):
    sess = _tg30_session(attributed_external_closures=_tg30_close_attributions())
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_tg30_open_ledger(st)
    engine._persist_fills(st)
    ex = SimpleNamespace(_om_or_load=lambda: _fake_om_tg30_closes())
    recover_attributed_external_position_closures(engine, st, sess, symbol=_SYM, executor=ex)
    n1 = len(st.fills)
    recover_attributed_external_position_closures(engine, st, sess, symbol=_SYM, executor=ex)
    assert len(st.fills) == n1 == 4
    ids = {str(getattr(f, "execution_id", "")) for f in st.fills}
    assert len(ids) == len(st.fills)


def test_flat_complete_ledger_unchanged_normal_retirement(env):
    """Regression: flat ledger still uses canonical retirement (ws5a contract)."""
    from research_charts.hlm_order_authority_v1 import ingest_ws_order_row
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id

    link = setup_order_link_id(_SETUP, "live-entry", generation=1)
    sess = {
        "symbol": _SYM,
        "live_setup_id": f"{_SETUP}-live",
        "trade_generation": 18,
        "entry_order_link_generation": 1,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "entry-flat-ok", "order_link_id": link}},
    }
    ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        reconcile={"ok": True, "positions": {"long": [], "short": []}, "positions_read": {"ok": True}},
    )
    ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": "entry-flat-ok",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
        }
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 18
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="e-flat-ok-open",
            order_id="entry-flat-ok",
            order_link_id=link,
            timestamp="1",
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=Decimal("500"),
            fill_price=Decimal("0.047"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="test",
        ),
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="e-flat-ok-close",
            order_id="close-flat-ok",
            order_link_id="",
            timestamp="2",
            side="Sell",
            position_idx=1,
            action=MAIN_LONG_CLOSE,
            qty=Decimal("500"),
            fill_price=Decimal("0.048"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="test",
        ),
    ]
    st.accounting = replay_ledger(st.fills, hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
    tg_before = sess["trade_generation"]
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=sess["live_setup_id"],
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out.get("released") and not out.get("accounting_recovery_pending")
    assert sess["trade_generation"] == tg_before + 1
    assert sess["entry_submit_status"] == FLAT_RECONCILE_STATUS