"""Cross-Lock shared execId — compatibility with actual post-recovery production ledger (isolated)."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests
from research_charts.hlm_worker_external_position_closure_v1 import (
    EXTERNAL_CLOSURE_DATA_SOURCE,
    clear_external_closure_test_state,
    cross_lock_physical_ledger_execution_id,
    recover_attributed_external_position_closures,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_CROSS_LOCK_EXEC = "3aec0b2f-e8a9-4edb-b8da-5fe6b1c71ed7"
_OID_CROSS_SHORT = "3aec0b2f-e8a9-4edb-b8da-5fe6b1c71ed7"
_OID_CROSS_LONG = "2377f99b-c84c-4677-838f-32be23f9290e"

FROZEN_FIVE_FILL_LEDGER = (
    Path(__file__).resolve().parent / "fixtures" / "hlm_tg20_five_fill_ledger_pre_cross_lock_long_v1.json"
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "0")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()
    yield iso
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()


def _load_production_fills() -> list[HlmSetupFill]:
    assert FROZEN_FIVE_FILL_LEDGER.is_file(), "frozen tg20 five-fill ledger fixture required"
    raw = json.loads(FROZEN_FIVE_FILL_LEDGER.read_text(encoding="utf-8"))
    assert len(raw.get("fills") or []) == 5
    out: list[HlmSetupFill] = []
    for row in raw["fills"]:
        out.append(
            HlmSetupFill(
                hedge_setup_id=_SETUP,
                symbol=_SYM,
                execution_id=str(row["execution_id"]),
                order_id=row.get("order_id"),
                order_link_id=row.get("order_link_id"),
                timestamp=str(row.get("timestamp") or ""),
                side=str(row.get("side") or ""),
                position_idx=int(row.get("positionIdx") or 0),
                action=str(row["action"]),
                qty=Decimal(str(row["qty"])),
                fill_price=Decimal(str(row["fill_price"])),
                fee=Decimal(str(row["fee"])) if row.get("fee") is not None else None,
                fee_currency=str(row.get("fee_currency") or "USDT"),
                data_source=str(row.get("data_source") or "WORKER"),
            )
        )
    return out


def _fake_om_missing_long_leg_only():
    from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM

    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "execId": _CROSS_LOCK_EXEC,
            "orderId": _OID_CROSS_LONG,
            "createType": "CreateByCloseAllCrossLocked_PassThrough",
            "execQty": "125",
            "execPrice": "0.04767",
            "execFee": "0.00327732",
            "feeCurrency": "USDT",
            "side": "Sell",
            "positionIdx": 1,
        }
    )
    return om


def _minimal_session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 20,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
        "attributed_external_closures": [
            {
                "trade_generation": 20,
                "order_id": _OID_CROSS_LONG,
                "exec_id": _CROSS_LOCK_EXEC,
                "classification": "cross_lock_physical_leg",
                "cross_lock_pair_order_id": _OID_CROSS_SHORT,
                "position_idx": 1,
                "operator": "test_compat",
            }
        ],
    }


def test_production_five_fill_ledger_recovers_missing_cross_lock_long_once(env, monkeypatch):
    fills = _load_production_fills()
    acct = replay_ledger(fills, hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
    assert acct.long_qty == Decimal("125") and acct.short_qty == Decimal("0")

    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 20
    st.fills = list(fills)
    st.accounting = acct
    ledger_path = engine._ledger_path(_SETUP)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(
        json.dumps(
            {"setup_id": _SETUP, "symbol": _SYM, "trade_generation": 20, "fills": [f.to_dict() for f in fills]},
            indent=2,
        ),
        encoding="utf-8",
    )

    session = _minimal_session()
    ex = SimpleNamespace(_om_or_load=lambda: _fake_om_missing_long_leg_only())
    out = recover_attributed_external_position_closures(engine, st, session, symbol=_SYM, executor=ex)
    assert out["ledger_flat"] is True
    assert st.accounting.long_qty == Decimal("0") and st.accounting.short_qty == Decimal("0")
    assert len(st.fills) == 6

    composite = cross_lock_physical_ledger_execution_id(
        exchange_exec_id=_CROSS_LOCK_EXEC, order_id=_OID_CROSS_LONG, position_idx=1
    )
    new_fill = st.fills[-1]
    assert new_fill.execution_id == composite
    assert new_fill.fee == Decimal("0.00327732")
    assert st.accounting.fees_paid == Decimal("0.03932984")
    assert new_fill.data_source == EXTERNAL_CLOSURE_DATA_SOURCE

    repeat = recover_attributed_external_position_closures(engine, st, session, symbol=_SYM, executor=ex)
    assert len(st.fills) == 6
    assert any(a.get("skipped") == "physical_leg_complete" for a in repeat.get("applied") or [])

    engine2 = HlmWorkerEngine()
    engine2._require_full = True
    st2 = engine2.ensure_setup(_SYM, _SETUP)
    engine2._load_fills(st2)
    assert len(st2.fills) == 6
    assert st2.accounting.long_qty == Decimal("0")