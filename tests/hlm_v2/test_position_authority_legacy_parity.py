"""Modular REST ingest parity vs legacy ``ingest_rest_reconcile`` (isolated)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.positions import CentralPositionAuthority, EvidenceScope

from research_charts.hlm_position_authority_v1 import (
    clear_position_authority_store,
    ingest_rest_reconcile,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_position_authority_store()
    pa = CentralPositionAuthority()
    pa.clear()
    yield pa
    clear_position_authority_store()
    pa.clear()


def _ok_rec_list(*rows: dict) -> dict:
    return {"ok": True, "positions": list(rows), "positions_read": {"ok": True, "transport_status": "success"}}


def _row(idx: int, size: str) -> dict:
    return {"symbol": "DOGEUSDT", "positionIdx": idx, "size": size, "avgPrice": "0.1", "side": "Buy" if idx == 1 else "Sell"}


COMPARE_KEYS = (
    "long_state",
    "short_state",
    "freshness",
    "data_validity",
    "reason",
    "current_long_qty",
    "current_short_qty",
    "last_confirmed_long_qty",
)


def _norm_bundle(bundle: dict) -> dict:
    out = {k: bundle.get(k) for k in COMPARE_KEYS}
    for k in ("current_long_qty", "current_short_qty", "last_confirmed_long_qty"):
        if out.get(k) is not None:
            out[k] = Decimal(str(out[k]))
    return out


def test_parity_long_500_short_250(env: CentralPositionAuthority) -> None:
    scope = EvidenceScope(symbol="DOGEUSDT", live_setup_id="hlm-doge-test-live", trade_generation=1)
    rec = _ok_rec_list(_row(1, "500"), _row(2, "250"))
    legacy = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
    )
    modular = env.read_bundle(scope)
    assert modular is not None
    assert _norm_bundle(legacy) == _norm_bundle(modular)


def test_parity_rest_failure_after_confirm(env: CentralPositionAuthority) -> None:
    scope = EvidenceScope(symbol="DOGEUSDT", live_setup_id="hlm-doge-test-live", trade_generation=1)
    rec_ok = _ok_rec_list(_row(1, "500"))
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec_ok,
    )
    rec_fail = {
        "ok": False,
        "reason": "http_error",
        "positions": None,
        "positions_read": {"ok": False, "transport_status": "http_error"},
    }
    legacy = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec_fail,
    )
    modular = env.ingest_rest_reconcile(scope=scope, reconcile=rec_fail)
    assert _norm_bundle(legacy) == _norm_bundle(modular)


def test_legacy_and_modular_share_confirmed_store(env: CentralPositionAuthority) -> None:
    scope = EvidenceScope(symbol="DOGEUSDT", live_setup_id="hlm-doge-test-live", trade_generation=1)
    rec = _ok_rec_list(_row(1, "500"), _row(2, "250"))
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
    )
    shared = env.read_bundle(scope)
    assert shared is not None
    assert _norm_bundle(shared)["current_long_qty"] == Decimal("500")