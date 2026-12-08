"""Automatic partial TP / re-hedge REAL chart binding — drawing sync + readiness ownership."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE, EXECUTION_STATUS_DRAFT, EXECUTION_STATUS_FILLED
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED
from research_charts.hlm_live_readiness_v1 import build_readiness
from research_charts.hlm_order_ownership_v1 import compact_order_link_id


class _Drawing:
    def __init__(self, drawing_id: str, metadata: dict, *, price: float = 0.044) -> None:
        self.drawing_id = drawing_id
        self.metadata = dict(metadata)
        self.drawing_type = "hline"
        self.symbol = "DOGEUSDT"
        self.price = price
        self.locked = False


class _DrawingsStore:
    def __init__(self, rows: list[_Drawing]) -> None:
        self._rows = {r.drawing_id: r for r in rows}

    def __contains__(self, drawing_id: object) -> bool:
        return str(drawing_id) in self._rows

    def get_drawings(self, symbol: str, include_hidden: bool = True) -> list[_Drawing]:
        return [d for d in self._rows.values() if d.symbol == symbol.upper()]

    def get_drawing(self, drawing_id: str) -> _Drawing:
        return self._rows[drawing_id]

    def update_drawing(self, drawing: _Drawing) -> None:
        self._rows[drawing.drawing_id] = drawing

    def remove_drawing(self, drawing_id: str) -> None:
        self._rows.pop(drawing_id, None)


def _workspace(*drawings: _Drawing) -> SimpleNamespace:
    store = _DrawingsStore(list(drawings))

    def _replace(d: _Drawing, metadata: dict | None = None, **kwargs: object) -> _Drawing:
        meta = dict(metadata or d.metadata)
        price = float(kwargs["price"]) if kwargs.get("price") is not None else d.price
        return _Drawing(d.drawing_id, meta, price=price)

    ws = SimpleNamespace(drawings=store, _trp={"dc_replace": _replace}, persisted=False)

    def _persist() -> None:
        ws.persisted = True

    ws.persist_drawings = _persist
    return ws


def _partial_tp_row(*, oid: str = "ptp-1", trig: str = "0.04400", qty: str = "100") -> dict:
    return {
        "orderId": oid,
        "symbol": "DOGEUSDT",
        "side": "Buy",
        "positionIdx": 2,
        "reduceOnly": True,
        "orderStatus": "Untriggered",
        "triggerPrice": trig,
        "qty": qty,
        "orderType": "Market",
    }


def test_readiness_compact_h_links_not_foreign():
    setup = "hlm-dogeusdt-chartbind"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    bundle = {
        "positions": {"long": [], "short": []},
        "open_orders": {"orders": [{"orderLinkId": link, "orderId": "oid-1"}]},
        "instrument_meta": {"ok": True},
        "reference_price": "0.05",
    }
    r = build_readiness(
        symbol="DOGEUSDT",
        planned_long_qty=Decimal("100"),
        exchange_bundle=bundle,
        hedge_setup_id=setup,
    )
    assert "non_hlm_open_orders" not in (r.get("conflicts") or [])


def test_readiness_foreign_order_still_conflicts():
    setup = "hlm-dogeusdt-chartbind"
    bundle = {
        "positions": {"long": [], "short": []},
        "open_orders": {"orders": [{"orderLinkId": "foreign-bot:1", "orderId": "x"}]},
        "instrument_meta": {"ok": True},
        "reference_price": "0.05",
    }
    r = build_readiness(
        symbol="DOGEUSDT",
        planned_long_qty=Decimal("100"),
        exchange_bundle=bundle,
        hedge_setup_id=setup,
    )
    assert "non_hlm_open_orders" in (r.get("conflicts") or [])


def test_bind_partial_tp_promotes_drawing_and_demotes_hedge_open(monkeypatch, tmp_path):
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
    from research_charts.hlm_live_partial_tp_bind_v1 import bind_partial_tp_after_create

    class _OM(BybitOrderManager):
        def __init__(self) -> None:
            super().__init__("", "")

        def fetch_open_orders(self, symbol, category="linear"):
            return [_partial_tp_row()]

    ex = MagicMock()
    ex._om_or_load = lambda: _OM()
    ex.reconcile_positions = MagicMock(return_value={})

    tp_d = _Drawing(
        "d-tp",
        {"hedge_action": "hedge_close_25", "execution_status": EXECUTION_STATUS_DRAFT, "owner": "HLM_SIM", "armed": False},
    )
    dup_d = _Drawing(
        "d-tp-dup",
        {"hedge_action": "hedge_close_25", "execution_status": EXECUTION_STATUS_DRAFT, "owner": "HLM_SIM", "armed": False},
    )
    hedge_d = _Drawing(
        "d-hedge",
        {
            "hedge_action": "hedge_open_50",
            "execution_status": EXECUTION_STATUS_ACTIVE,
            "owner": "HLM_REAL",
            "armed": True,
            "hlm_exchange_order_id": "h-oid",
        },
        price=0.04875,
    )
    ws = _workspace(tp_d, dup_d, hedge_d)

    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-x-live",
        "entry_order_link_generation": 1,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "tp_ack": True, "tp_state": "TP_ACTIVE"},
    }
    line = {"hedge_action": "hedge_close_25", "sim_drawing_id": "d-tp", "live_line_ref": "close-ref"}
    hedge_line = {
        "hedge_action": "hedge_open_50",
        "sim_drawing_id": "d-hedge",
        "live_line_ref": "hedge-ref",
        "exchange_status": EXECUTION_STATUS_ACTIVE,
    }
    preview = {"symbol": "DOGEUSDT", "live_setup_id": "hlm-x-live", "action_lines": [hedge_line, line], "revision": 1}

    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(tmp_path / "preview"))
    out = bind_partial_tp_after_create(
        session_doc=session,
        preview=preview,
        live_line_ref="close-ref",
        line=line,
        expected_qty=Decimal("100"),
        expected_trigger=Decimal("0.04400"),
        executor=ex,
        symbol="DOGEUSDT",
        open_orders_before=[],
        workspace=ws,
    )
    assert out.get("bound") is True
    assert out.get("drawing_sync", {}).get("metadata_updated") is True
    tp_meta = ws.drawings.get_drawing("d-tp").metadata
    assert tp_meta.get("execution_status") == EXECUTION_STATUS_ACTIVE
    assert tp_meta.get("hlm_exchange_order_id") == "ptp-1"
    assert tp_meta.get("hlm_exit_kind") == "hedge_close_25_real"
    assert "d-tp-dup" not in ws.drawings._rows
    hedge_meta = ws.drawings.get_drawing("d-hedge").metadata
    assert hedge_meta.get("execution_status") == EXECUTION_STATUS_FILLED
    assert hedge_meta.get("armed") is False
    assert hedge_line.get("exchange_status") == EXECUTION_STATUS_FILLED


def test_bind_rehedge_promotes_violet_drawing(monkeypatch, tmp_path):
    from research_charts.hlm_live_rehedge_bind_v1 import bind_rehedge_after_create

    rh_d = _Drawing(
        "d-rh",
        {"hedge_action": "re_hedge_50", "execution_status": EXECUTION_STATUS_DRAFT, "owner": "HLM_SIM", "armed": False},
        price=0.04854,
    )
    ws = _workspace(rh_d)
    link = compact_order_link_id("hlm-dogeusdt-chartbind", "re-hedge-50", generation=1)

    def _fetch(_executor, *, symbol: str) -> list[dict]:
        return [
            {
                "orderId": "rh-1",
                "orderLinkId": link,
                "side": "Sell",
                "triggerPrice": "0.04854",
                "qty": "125",
                "reduceOnly": False,
            }
        ]

    monkeypatch.setattr("research_charts.hlm_live_rehedge_bind_v1.fetch_open_order_rows", _fetch)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(tmp_path / "preview"))

    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-chartbind-live",
        "entry_order_link_generation": 1,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"rehedge_state": "REHEDGE_ACTIVE"},
    }
    line = {
        "hedge_action": "re_hedge_50",
        "sim_drawing_id": "d-rh",
        "live_line_ref": "rh-ref",
        "order_link_id": link,
    }
    preview = {"symbol": "DOGEUSDT", "live_setup_id": session["live_setup_id"], "action_lines": [line], "revision": 2}

    out = bind_rehedge_after_create(
        session_doc=session,
        preview=preview,
        live_line_ref="rh-ref",
        line=line,
        expected_qty=Decimal("125"),
        expected_trigger=Decimal("0.04854"),
        executor=MagicMock(),
        symbol="DOGEUSDT",
        open_orders_before=[],
        workspace=ws,
    )
    assert out.get("bound") is True
    meta = ws.drawings.get_drawing("d-rh").metadata
    assert meta.get("hlm_exchange_order_id") == "rh-1"
    assert meta.get("hlm_exit_kind") == "re_hedge_real"
    assert line.get("exchange_status") == EXECUTION_STATUS_ACTIVE