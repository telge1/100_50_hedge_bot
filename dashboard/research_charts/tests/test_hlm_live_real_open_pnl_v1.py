"""REAL status open P&L enrichment (read-only path)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_live_real_open_pnl_v1 import enrich_real_open_pnl_status_fields
from research_charts.hlm_live_real_status_v1 import enrich_hlm_status_from_real_session
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    UNKNOWN,
    ingest_rest_reconcile,
)
from research_charts.hlm_position_model_v1 import compute_unrealised_long_pnl, compute_unrealised_short_pnl


_SYM = "DOGEUSDT"
_LIVE_SID = "hlm-dogeusdt-test-live"
_GEN = 15


def _session(**pa: object) -> dict:
    base_pa = {
        "symbol": _SYM,
        "live_setup_id": _LIVE_SID,
        "trade_generation": _GEN,
        "current_long_qty": "0",
        "current_short_qty": "0",
        "observed_rest_long_qty": "0",
        "observed_rest_short_qty": "0",
        "long_state": CONFIRMED_FLAT,
        "short_state": CONFIRMED_FLAT,
        "source": "rest_position_snapshot",
        "mark_price": "0.05000",
    }
    base_pa.update(pa)
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE_SID,
        "trade_generation": _GEN,
        "real_session_active": True,
        "position_authority": base_pa,
    }


def test_a_flat_positions_zero_pnl():
    out = enrich_real_open_pnl_status_fields({"pnl": {}, "position": {}}, symbol=_SYM, session=_session())
    assert out["pnl"]["long_pnl"] == "0.000000"
    assert out["pnl"]["short_pnl"] == "0.000000"


def test_b_open_long_positive_and_negative():
    mark = Decimal("0.05000")
    avg = Decimal("0.04900")
    qty = Decimal("500")
    up = compute_unrealised_long_pnl(size=qty, avg_price=avg, mark_price=mark)
    sess = _session(
        current_long_qty="500",
        observed_rest_long_qty="500",
        long_avg_price="0.04900",
        long_state=CONFIRMED_ACTIVE,
        long_unrealised_pnl=format(up, "f"),
    )
    out = enrich_real_open_pnl_status_fields({"pnl": {}}, symbol=_SYM, session=sess)
    assert Decimal(out["pnl"]["long_pnl"]) == up
    assert out["pnl"]["short_pnl"] == "0.000000"

    mark2 = Decimal("0.04800")
    up_neg = compute_unrealised_long_pnl(size=qty, avg_price=avg, mark_price=mark2)
    sess2 = _session(
        current_long_qty="500",
        observed_rest_long_qty="500",
        long_avg_price="0.04900",
        long_state=CONFIRMED_ACTIVE,
        mark_price="0.04800",
        long_unrealised_pnl=None,
    )
    out2 = enrich_real_open_pnl_status_fields({"pnl": {}}, symbol=_SYM, session=sess2)
    assert Decimal(out2["pnl"]["long_pnl"]) == up_neg


def test_c_open_short_signed_pnl():
    qty = Decimal("250")
    avg = Decimal("0.04950")
    mark = Decimal("0.04900")
    up = compute_unrealised_short_pnl(size=qty, avg_price=avg, mark_price=mark)
    sess = _session(
        current_short_qty="250",
        observed_rest_short_qty="250",
        short_avg_price="0.04950",
        short_state=CONFIRMED_ACTIVE,
        short_unrealised_pnl=format(up, "f"),
    )
    out = enrich_real_open_pnl_status_fields({"pnl": {}}, symbol=_SYM, session=sess)
    assert Decimal(out["pnl"]["short_pnl"]) == up


def test_d_both_open_cumulative_signed_sum():
    sess = _session(
        current_long_qty="500",
        observed_rest_long_qty="500",
        long_avg_price="0.04900",
        long_state=CONFIRMED_ACTIVE,
        long_unrealised_pnl="0.50",
        current_short_qty="250",
        observed_rest_short_qty="250",
        short_avg_price="0.04950",
        short_state=CONFIRMED_ACTIVE,
        short_unrealised_pnl="0.125",
    )
    out = enrich_real_open_pnl_status_fields({"pnl": {}}, symbol=_SYM, session=sess)
    combined = Decimal(out["pnl"]["long_pnl"]) + Decimal(out["pnl"]["short_pnl"])
    assert combined == Decimal("0.625")


def test_e_mark_price_projected_to_position():
    sess = _session(mark_price="0.05123")
    out = enrich_real_open_pnl_status_fields({"pnl": {}, "position": {}}, symbol=_SYM, session=sess)
    assert out["position"]["mark_price"] == "0.05123"


def test_f_partial_qty_uses_remaining_when_ws_qty_differs_from_rest():
    sess = _session(
        current_long_qty="250",
        observed_rest_long_qty="500",
        long_avg_price="0.04900",
        long_state=CONFIRMED_ACTIVE,
        mark_price="0.05000",
        long_unrealised_pnl="0.99",
        source="position_evidence_hints",
    )
    out = enrich_real_open_pnl_status_fields({"pnl": {}}, symbol=_SYM, session=sess)
    expected = compute_unrealised_long_pnl(
        size=Decimal("250"), avg_price=Decimal("0.04900"), mark_price=Decimal("0.05000")
    )
    assert Decimal(out["pnl"]["long_pnl"]) == expected


def test_g_unknown_state_leaves_null_not_zero():
    sess = _session(long_state=UNKNOWN, current_long_qty=None, long_unrealised_pnl="1.00")
    out = enrich_real_open_pnl_status_fields({"pnl": {"long_pnl": None}}, symbol=_SYM, session=sess)
    assert out["pnl"]["long_pnl"] is None


def test_h_wrong_trade_generation_no_pnl_mutation():
    sess = _session()
    sess["trade_generation"] = 99
    out = enrich_real_open_pnl_status_fields({"pnl": {}}, symbol=_SYM, session=sess)
    assert "long_pnl" not in out["pnl"] or out["pnl"].get("long_pnl") is None


def test_rest_ingest_forwards_bybit_unrealised_pnl():
    rec = {
        "ok": True,
        "positions": [
            {
                "symbol": _SYM,
                "positionIdx": 1,
                "size": "500",
                "avgPrice": "0.04900",
                "side": "Buy",
                "unrealisedPnl": "0.50",
                "markPrice": "0.05100",
            },
            {
                "symbol": _SYM,
                "positionIdx": 2,
                "size": "0",
                "avgPrice": "0",
                "side": "",
                "unrealisedPnl": "0",
                "markPrice": "0.05100",
            },
        ],
    }
    bundle = ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE_SID,
        trade_generation=_GEN,
        reconcile=rec,
    )
    assert Decimal(str(bundle["long_unrealised_pnl"])) == Decimal("0.50")
    assert Decimal(str(bundle["mark_price"])) == Decimal("0.05100")


def test_enrich_hlm_status_from_real_session_path(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_setup_registry_v1.setup_id_for_symbol",
        lambda sym: "hlm-dogeusdt-test",
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.live_setup_id_from_hedge",
        lambda setup: _LIVE_SID,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_status_v1.enrich_real_exit_status_fields",
        lambda base, **k: base,
    )
    session = _session(
        current_long_qty="500",
        observed_rest_long_qty="500",
        long_avg_price="0.04900",
        long_state=CONFIRMED_ACTIVE,
        long_unrealised_pnl="0.40",
    )
    session["hedge_lifecycle_p1hfg"] = {"hedge_cum_filled_qty": "0"}
    base = {
        "symbol": _SYM,
        "position": {},
        "pnl": {"long_pnl": None, "short_pnl": None},
    }
    out = enrich_hlm_status_from_real_session(base, _SYM, session, lines=[])
    assert out["pnl"]["long_pnl"] == "0.400000"
    assert out["pnl"]["short_pnl"] == "0.000000"


def test_sim_paths_do_not_import_real_open_pnl_enrich():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    svc = (root / "hlm_hedge_service_v1.py").read_text(encoding="utf-8")
    assert "enrich_real_open_pnl" not in svc
    real = (root / "hlm_live_real_status_v1.py").read_text(encoding="utf-8")
    assert "enrich_real_open_pnl_status_fields" in real