"""Cross-Lock per-leg fee booking + historical archive fee correction sidecar."""

from __future__ import annotations

import json
import shutil
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_historical_archive_fee_correction_v1 import (
    apply_archive_fee_correction,
    build_archive_fee_adjustment,
    replay_archive_worker_accounting,
)
from research_charts.hlm_worker_external_position_closure_v1 import cross_lock_fee_for_physical_leg

_ARCHIVE = Path(
    "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data"
    "/hlm_real_trade_archive_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_tg20_20261212T130035Z.json"
)
_LEG_ID = "3aec0b2f-e8a9-4edb-b8da-5fe6b1c71ed7#xl#2377f99b-c84c-4677-838f-32be23f9290e:1"


def test_cross_lock_books_rest_fee_without_sibling_suppression():
    fee, note = cross_lock_fee_for_physical_leg(
        rest_fee=Decimal("0.00327732"),
        attribution={"classification": "cross_lock_physical_leg"},
    )
    assert fee == Decimal("0.00327732")
    assert note == "cross_lock_rest_fee_per_physical_leg"


def test_operator_single_economic_fee_confirmed_zero():
    fee, note = cross_lock_fee_for_physical_leg(
        rest_fee=Decimal("0.00327732"),
        attribution={"single_economic_fee_confirmed": True},
    )
    assert fee == Decimal("0")
    assert note == "operator_single_economic_fee_confirmed"


def test_archive_fee_correction_idempotent(tmp_path):
    assert _ARCHIVE.is_file()
    copy = tmp_path / "archive.json"
    shutil.copy(_ARCHIVE, copy)
    doc = json.loads(copy.read_text(encoding="utf-8"))
    before_fills = json.dumps(doc["worker_trade_archive"]["fills"])
    adj = build_archive_fee_adjustment(
        ledger_execution_id=_LEG_ID,
        incremental_fee_usdt=Decimal("0.00327732"),
        evidence={"source": "bybit_closed_pnl", "order_id": "2377f99b-c84c-4677-838f-32be23f9290e"},
        operator="test_fee_correction",
    )
    out1 = apply_archive_fee_correction(doc, adj, operator="test_fee_correction")
    assert out1.get("applied") is True
    assert out1["recomputed_accounting"]["fees_paid"] == "0.03932984"
    assert out1["recomputed_accounting"]["realized_gross_pnl"] == "-0.00625000"
    assert out1["recomputed_accounting"]["net_pnl"] == "-0.04557984"
    assert json.dumps(doc["worker_trade_archive"]["fills"]) == before_fills

    out2 = apply_archive_fee_correction(doc, adj, operator="test_fee_correction")
    assert out2.get("skipped") == "adjustment_already_recorded"


def test_tg21_empty_ledger_unaffected():
    ledger = Path(
        "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data"
        "/hlm_worker/ledger_hlm-dogeusdt-baee881d.json"
    )
    if ledger.is_file():
        raw = json.loads(ledger.read_text(encoding="utf-8"))
        assert int(raw.get("trade_generation") or 0) == 21
        assert raw.get("fills") == []


def test_archive_replay_matches_stored_before_correction():
    doc = json.loads(_ARCHIVE.read_text(encoding="utf-8"))
    replay = replay_archive_worker_accounting(doc["worker_trade_archive"])
    assert replay["fees_paid"] == "0.03605252"
    assert replay["realized_gross_pnl"] == "-0.00625000"