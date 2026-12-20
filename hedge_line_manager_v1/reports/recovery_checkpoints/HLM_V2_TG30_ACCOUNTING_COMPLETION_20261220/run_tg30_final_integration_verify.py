#!/usr/bin/env python3
"""Isolated DEV: full TG30 accounting lifecycle verification (no production, no code changes)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[4]
DASHBOARD = REPO / "dashboard"
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(DASHBOARD))
sys.path.insert(0, str(DASHBOARD / "research_charts" / "scripts"))

os.environ["HLM_ALLOW_STATE_WRITES"] = "1"
os.environ["HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM"] = "1"
os.environ["HLM_LIVE_REAL_WRITES"] = "0"
os.environ["HLM_LIVE_USER_REAL_ARMED"] = "0"

from research_charts.hlm_flat_accounting_recovery_v1 import (  # noqa: E402
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    maybe_finalize_flat_accounting_recovery_at_worker_tick,
    session_accounting_recovery_pending,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF  # noqa: E402
from research_charts.hlm_live_flat_position_reconcile_v1 import (  # noqa: E402
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session  # noqa: E402
from research_charts.hlm_order_authority_v1 import clear_order_authority_store  # noqa: E402
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile  # noqa: E402
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN  # noqa: E402
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine  # noqa: E402
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests  # noqa: E402
from research_charts.hlm_worker_external_position_closure_v1 import (  # noqa: E402
    EXTERNAL_CLOSURE_DATA_SOURCE,
    clear_external_closure_test_state,
    recover_attributed_external_position_closures,
)

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM  # noqa: E402

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TG = 30

_ENTRY_OID = "6c345ac5-8901-418b-b8f2-235601b7b783"
_ENTRY_LINK = "h:bb600d70:1de5c1b1:g15"
_ENTRY_EXEC = "cd0492c8-0498-544a-b8c2-e31c78becb44"
_HEDGE_OID = "ff2fd9f4-d534-4b01-a1d2-5856325aeddc"
_HEDGE_LINK = "h:bb600d70:5498bb75:g30"
_HEDGE_EXEC = "ad463f90-a023-58a6-91d5-a044f8d849be"
_SHORT_CLOSE_OID = "47ed4f68-490c-4882-9874-ec9dd94452f7"
_SHORT_CLOSE_EXEC = "f5c1d332-64d1-5bfe-8016-43b7ffb0cee8"
_LONG_CLOSE_OID = "35024e70-0dcb-4815-9056-da127b7a5507"
_LONG_CLOSE_EXEC = "3befd6f9-543b-52a1-8e34-f7251b6ffe37"

_EXPECTED_EXIDS = (
    _ENTRY_EXEC,
    _HEDGE_EXEC,
    _SHORT_CLOSE_EXEC,
    _LONG_CLOSE_EXEC,
)

_PROD_FEES = {
    _ENTRY_EXEC: Decimal("0.013574"),
    _HEDGE_EXEC: Decimal("0.00679938"),
    _SHORT_CLOSE_EXEC: Decimal("0.006798"),
    _LONG_CLOSE_EXEC: Decimal("0.0135795"),
}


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
        reconcile={"ok": True, "positions": {"long": [], "short": []}, "positions_read": {"ok": True}},
    )


def _tg30_session() -> dict:
    return {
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
        "attributed_external_closures": [
            {
                "trade_generation": _TG,
                "order_id": _SHORT_CLOSE_OID,
                "exec_id": _SHORT_CLOSE_EXEC,
                "position_idx": 2,
                "classification": "native_position_stop_historical",
                "operator": "tg30_final_integration_attribution",
            },
            {
                "trade_generation": _TG,
                "order_id": _LONG_CLOSE_OID,
                "exec_id": _LONG_CLOSE_EXEC,
                "position_idx": 1,
                "classification": "native_position_stop_historical",
                "operator": "tg30_final_integration_attribution",
            },
        ],
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_FILLED", "first_tp_done": True},
    }


def _seed_open_ledger(st) -> None:
    st.recorded_trade_generation = _TG
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id=_ENTRY_EXEC,
            order_id=_ENTRY_OID,
            order_link_id=_ENTRY_LINK,
            timestamp="1797786067703",
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=Decimal("500"),
            fill_price=Decimal("0.04936"),
            fee=_PROD_FEES[_ENTRY_EXEC],
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id=_HEDGE_EXEC,
            order_id=_HEDGE_OID,
            order_link_id=_HEDGE_LINK,
            timestamp="1797786225168",
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=Decimal("250"),
            fill_price=Decimal("0.04945"),
            fee=_PROD_FEES[_HEDGE_EXEC],
            fee_currency="USDT",
            data_source="WORKER",
        ),
    ]
    st.accounting = replay_ledger(st.fills, hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")


def _fake_om_tg30_rest():
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "execId": _SHORT_CLOSE_EXEC,
            "orderId": _SHORT_CLOSE_OID,
            "execType": "Trade",
            "execQty": "250",
            "execPrice": "0.04944",
            "execFee": str(_PROD_FEES[_SHORT_CLOSE_EXEC]),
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
            "execFee": str(_PROD_FEES[_LONG_CLOSE_EXEC]),
            "feeCurrency": "USDT",
            "side": "Sell",
            "createType": "CreateByClosing",
            "execTime": "1797786367816",
            "closedSize": "500",
        }
    )
    return om


class _Monkey:
    def setattr(self, target, name, val):
        return None

    def setenv(self, key, val):
        os.environ[key] = val

    def delenv(self, key, raising=False):
        os.environ.pop(key, None)


def main() -> int:
    report: dict = {
        "candidate_sha": "e794f95318d2a8b9ffeb5a95782fcd7059fb7287",
        "mode": "isolated_dev",
        "tg30_production_exec_ids": list(_EXPECTED_EXIDS),
        "steps": {},
        "verdict": "BLOCKED",
    }
    blockers: list[str] = []

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        iso = apply_hlm_test_isolation(_Monkey(), td_path / "iso")
        worker_dir = iso["ud"] / "hlm_worker"
        worker_dir.mkdir(parents=True, exist_ok=True)
        import research_charts.hlm_worker_status_v1 as wst

        def _wdir():
            return worker_dir

        wst.worker_data_dir = _wdir  # type: ignore[method-assign]
        from research_charts import hlm_setup_registry_v1 as reg_mod

        reg_mod._save({_SYM: _SETUP})
        clear_position_authority_store()
        clear_order_authority_store()
        clear_external_closure_test_state()
        clear_recovery_cooldown_for_tests()

        exec_root = td_path / "exec"
        exec_root.mkdir(parents=True, exist_ok=True)
        os.environ["HLM_LIVE_REAL_EXEC_DATA_DIR"] = str(exec_root)

        sess = _tg30_session()
        _seed_flat_authority(sess)
        save_real_session(sess, root=exec_root)

        engine = HlmWorkerEngine()
        st = engine.ensure_setup(_SYM, _SETUP)
        _seed_open_ledger(st)
        engine._persist_fills(st)

        report["steps"]["initial_ledger"] = {
            "long_qty": str(st.accounting.long_qty),
            "short_qty": str(st.accounting.short_qty),
            "fill_count": len(st.fills),
        }

        tg0 = int(sess["trade_generation"])
        step1 = reconcile_flat_position_lifecycle_session(
            symbol=_SYM,
            live_setup_id=_LIVE,
            session=sess,
            exchange_snapshot=_flat_snap(),
            worker_state=st,
            worker_accounting={"long_qty": "500", "short_qty": "250"},
            exec_root=exec_root,
            persist_preview=False,
        )
        report["steps"]["flat_reconcile"] = {
            "accounting_recovery_pending": step1.get("accounting_recovery_pending"),
            "entry_submit_status": sess.get("entry_submit_status"),
            "trade_generation": sess.get("trade_generation"),
            "remaining_deficits": step1.get("remaining_deficits"),
        }
        if not step1.get("accounting_recovery_pending"):
            blockers.append("step1_expected_accounting_recovery_pending")
        if int(sess["trade_generation"]) != tg0:
            blockers.append("step1_trade_generation_advanced_prematurely")
        if sess["entry_submit_status"] != FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS:
            blockers.append("step1_wrong_entry_submit_status")

        engine._load_fills(st)
        if st.accounting.long_qty != Decimal("500") or st.accounting.short_qty != Decimal("250"):
            blockers.append("step1_ledger_mutated")

        om = _fake_om_tg30_rest()
        ex = SimpleNamespace(_om_or_load=lambda: om)
        sess_disk = load_real_session(_SYM, _LIVE, root=exec_root) or sess
        if not session_accounting_recovery_pending(sess_disk):
            blockers.append("step1_session_not_pending_on_disk")

        import shutil

        econ_root = td_path / "econ"
        econ_root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(exec_root, econ_root / "exec", dirs_exist_ok=True)
        shutil.copytree(worker_dir, econ_root / "worker", dirs_exist_ok=True)

        step2 = maybe_finalize_flat_accounting_recovery_at_worker_tick(
            symbol=_SYM,
            live_setup_id=_LIVE,
            executor=ex,
            session_doc=sess_disk,
        )
        report["steps"]["finalize"] = {
            "finalized": (step2 or {}).get("finalized"),
            "external_closure_recovery": (step2 or {}).get("external_closure_recovery"),
            "entry_submit_status": (step2 or {}).get("entry_submit_status"),
        }

        sess_after = load_real_session(_SYM, _LIVE, root=exec_root) or sess
        st_after = engine.ensure_setup(_SYM, _SETUP)
        engine._load_fills(st_after)

        applied = list(sess_after.get("attributed_external_closure_applied") or [])
        applied_exec_ids = [str(r.get("exchange_exec_id") or r.get("exec_id") or "") for r in applied]
        report["steps"]["post_finalize_session"] = {
            "trade_generation_session": sess_after.get("trade_generation"),
            "entry_submit_status": sess_after.get("entry_submit_status"),
            "terminal_entry_records": len(sess_after.get("terminal_entry_records") or []),
            "attributed_external_closure_applied_count": len(applied),
            "attributed_external_closure_applied_exec_ids": applied_exec_ids,
            "worker_ledger_fill_count_on_disk_after_retire": len(st_after.fills),
        }

        if not (step2 and step2.get("finalized")):
            blockers.append("step2_finalize_not_finalized")
        if sess_after["entry_submit_status"] != FLAT_RECONCILE_STATUS:
            blockers.append("step2_not_flat_reconciled")
        if int(sess_after["trade_generation"]) != tg0 + 1:
            blockers.append("step2_trade_generation_not_advanced")
        if sess_after.get("accounting_recovery_pending"):
            blockers.append("step2_accounting_recovery_still_pending")
        if len(sess_after.get("terminal_entry_records") or []) < 1:
            blockers.append("step2_no_terminal_archive")

        for eid in (_SHORT_CLOSE_EXEC, _LONG_CLOSE_EXEC):
            if eid not in applied_exec_ids:
                blockers.append(f"post_finalize_missing_applied_exec:{eid}")

        st_econ = HlmWorkerEngine()
        st_econ._require_full = True
        prev_wdir = wst.worker_data_dir
        wst.worker_data_dir = lambda: econ_root / "worker"  # type: ignore[method-assign]
        os.environ["HLM_LIVE_REAL_EXEC_DATA_DIR"] = str(econ_root / "exec")
        st_state = st_econ.ensure_setup(_SYM, _SETUP)
        st_econ._load_fills(st_state)
        sess_econ = load_real_session(_SYM, _LIVE, root=econ_root / "exec") or sess_disk
        econ_rec = recover_attributed_external_position_closures(
            st_econ, st_state, sess_econ, symbol=_SYM, executor=ex
        )
        exec_ids_econ = [str(getattr(f, "execution_id", "")) for f in st_state.fills]
        report["steps"]["economics_after_attributed_rest_on_pending_clone"] = {
            "recovery": econ_rec,
            "fill_count": len(st_state.fills),
            "execution_ids": exec_ids_econ,
            "long_qty": str(st_state.accounting.long_qty),
            "short_qty": str(st_state.accounting.short_qty),
            "fees_paid": str(st_state.accounting.fees_paid),
            "realized_gross_pnl": str(st_state.accounting.realized_gross_pnl),
        }
        for eid in _EXPECTED_EXIDS:
            if eid not in exec_ids_econ:
                blockers.append(f"economics_missing_exec_id:{eid}")
        if len(exec_ids_econ) != len(set(exec_ids_econ)):
            blockers.append("economics_duplicate_execution_ids")
        if st_state.accounting.long_qty != 0 or st_state.accounting.short_qty != 0:
            blockers.append("economics_ledger_not_flat")
        fee_sum = sum((getattr(f, "fee", None) or Decimal("0")) for f in st_state.fills)
        report["steps"]["fee_audit"] = {
            "sum_fill_fees": str(fee_sum),
            "ledger_fees_paid": str(st_state.accounting.fees_paid),
            "realized_gross_pnl": str(st_state.accounting.realized_gross_pnl),
            "production_fee_refs": {k: str(v) for k, v in _PROD_FEES.items()},
        }
        ext_count = sum(
            1 for f in st_state.fills if getattr(f, "data_source", "") == EXTERNAL_CLOSURE_DATA_SOURCE
        )
        if ext_count != 2:
            blockers.append(f"expected_2_external_fills_got_{ext_count}")
        n_before = len(st_state.fills)
        recover_attributed_external_position_closures(st_econ, st_state, sess_econ, symbol=_SYM, executor=ex)
        if len(st_state.fills) != n_before:
            blockers.append("dedupe_failed_after_repeat_external_recovery")
        wst.worker_data_dir = prev_wdir  # type: ignore[method-assign]
        os.environ["HLM_LIVE_REAL_EXEC_DATA_DIR"] = str(exec_root)

        report["blockers"] = blockers
        report["verdict"] = "PASS" if not blockers else "BLOCKED"

    out_path = Path(__file__).parent / "FINAL_INTEGRATION_VERIFICATION_20261220.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())