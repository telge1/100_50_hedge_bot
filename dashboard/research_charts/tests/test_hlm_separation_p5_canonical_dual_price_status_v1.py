"""P5 — F15-B canonical dual-price status (chart geometry vs exchange trigger)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from research_charts.hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from research_charts.hlm_hedge_schema_v1 import build_hedge_metadata
from research_charts.hlm_hedge_service_v1 import (
    _canonical_exchange_trigger_for_status_line,
    hlm_status,
    list_hedge_lines,
)
from research_charts.hlm_live_drawing_ownership_release_v1 import HLM_REAL_OWNER
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests

_SYM = "DOGEUSDT"
_REG = "hlm-p5-dual-price"


def _real_tp_meta(*, meta_trigger: str | None = "0.04883", sim_lane_visible: bool = True) -> dict:
    """SIM-lane-visible row with REAL exchange binding metadata (F15 incident shape)."""
    meta = build_hedge_metadata(
        hedge_action="hedge_close_25",
        trigger_direction="down",
        hedge_setup_id=_REG if sim_lane_visible else "hlm-p5-live",
    )
    meta["owner"] = HLM_SIM_OWNER if sim_lane_visible else HLM_REAL_OWNER
    meta["execution_status"] = "ACTIVE"
    meta["hlm_exchange_order_id"] = "tp-p5"
    if meta_trigger is not None:
        meta["hlm_exchange_trigger_price"] = meta_trigger
    meta["armed"] = False
    return meta


class _DrawingStore:
    def __init__(self, drawings: list) -> None:
        self._drawings = drawings

    def get_drawings(self, symbol: str, include_hidden: bool = True):
        return [d for d in self._drawings if d.symbol == symbol]


def test_p5_canonical_helper_prefers_order_map_over_stale_metadata():
    meta = _real_tp_meta(meta_trigger="0.04908")
    sess = {
        "order_map": {
            "close-ref": {
                "order_id": "tp-p5",
                "drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "confirmed_trigger_price": "0.04883",
            }
        }
    }
    trig = _canonical_exchange_trigger_for_status_line(drawing_id="d-tp", meta=meta, sess_doc=sess)
    assert trig == "0.04883"


def test_p5_canonical_helper_falls_back_to_metadata_without_order_map():
    meta = _real_tp_meta(meta_trigger="0.04883")
    trig = _canonical_exchange_trigger_for_status_line(drawing_id="d-tp", meta=meta, sess_doc=None)
    assert trig == "0.04883"


def test_p5_canonical_helper_no_synthetic_price_when_unbound():
    meta = build_hedge_metadata(
        hedge_action="hedge_open_50",
        trigger_direction="down",
        hedge_setup_id=_REG,
    )
    meta["owner"] = HLM_SIM_OWNER
    trig = _canonical_exchange_trigger_for_status_line(drawing_id="d-sim", meta=meta, sess_doc=None)
    assert trig is None


def test_p5_list_hedge_lines_dual_price_incident_shape(monkeypatch):
    """Reproduce F15 incident: chart 0.04908 vs exchange 0.04883 — both exposed in status lines."""
    drawing = SimpleNamespace(
        drawing_id="d-tp",
        symbol=_SYM,
        drawing_type="hline",
        price=0.04908,
        metadata=_real_tp_meta(),
    )
    ws = SimpleNamespace(drawings=_DrawingStore([drawing]))
    monkeypatch.setattr(
        "research_charts.hlm_setup_lane_v1.active_setup_id_for_sim_lane",
        lambda _s: _REG,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.live_setup_id_from_hedge",
        lambda _s: "hlm-p5-live",
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: {"action_lines": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1._load_real_session_doc_for_preview",
        lambda *a, **k: {
            "real_session_active": True,
            "order_map": {
                "close-ref": {
                    "order_id": "tp-p5",
                    "drawing_id": "d-tp",
                    "confirmed_trigger_price": "0.04883",
                }
            },
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_overlay_exclusivity_v1.sim_hline_suppressed_for_canonical_real",
        lambda *a, **k: False,
    )
    rows = list_hedge_lines(ws, symbol=_SYM)
    assert len(rows) == 1
    row = rows[0]
    assert Decimal(str(row["price"])) == Decimal("0.04908")
    assert row["exchange_trigger_price"] == "0.04883"
    assert Decimal(str(row["price"])) != Decimal(str(row["exchange_trigger_price"]))


def test_p5_order_map_does_not_cross_contaminate_unrelated_sim_line(monkeypatch):
    sim_meta = build_hedge_metadata(
        hedge_action="hedge_open_50",
        trigger_direction="down",
        hedge_setup_id=_REG,
    )
    sim_meta["owner"] = HLM_SIM_OWNER
    sim_d = SimpleNamespace(
        drawing_id="d-sim",
        symbol=_SYM,
        drawing_type="hline",
        price=0.04700,
        metadata=sim_meta,
    )
    ws = SimpleNamespace(drawings=_DrawingStore([sim_d]))
    monkeypatch.setattr(
        "research_charts.hlm_setup_lane_v1.active_setup_id_for_sim_lane",
        lambda _s: _REG,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.live_setup_id_from_hedge",
        lambda _s: "hlm-p5-live",
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: {"action_lines": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1._load_real_session_doc_for_preview",
        lambda *a, **k: {
            "real_session_active": True,
            "order_map": {
                "close-ref": {
                    "order_id": "tp-p5",
                    "drawing_id": "d-tp-other",
                    "confirmed_trigger_price": "0.04883",
                }
            },
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_overlay_exclusivity_v1.sim_hline_suppressed_for_canonical_real",
        lambda *a, **k: False,
    )
    rows = list_hedge_lines(ws, symbol=_SYM)
    assert len(rows) == 1
    assert rows[0]["exchange_trigger_price"] is None
    assert Decimal(str(rows[0]["price"])) == Decimal("0.04700")


@pytest.fixture()
def p5_ws(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "p5")
    paths["sim"].joinpath("hlm_symbol_setups.json").write_text(json.dumps({_SYM: _REG}), encoding="utf-8")
    ws = reset_workspace_for_tests()
    return ws


def test_p5_hlm_status_lines_carry_distinct_prices_when_divergent(p5_ws, monkeypatch):
    """End-to-end status payload: lines[].price vs lines[].exchange_trigger_price."""
    d = p5_ws._trp["make_hline"](symbol=_SYM, price=0.04908, created_on_timeframe="5m")
    p5_ws.drawings.add_drawing(d)
    meta = dict(d.metadata or {})
    meta.update(_real_tp_meta())
    d.metadata = meta
    d.price = 0.04908
    p5_ws.drawings.update_drawing(d)
    p5_ws.persist_drawings()

    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1._load_real_session_doc_for_preview",
        lambda *a, **k: {
            "real_session_active": True,
            "order_map": {
                "close-ref": {
                    "order_id": "tp-p5",
                    "drawing_id": d.drawing_id,
                    "confirmed_trigger_price": "0.04883",
                }
            },
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_overlay_exclusivity_v1.sim_hline_suppressed_for_canonical_real",
        lambda *a, **k: False,
    )
    st = hlm_status(p5_ws, symbol=_SYM)
    tp_rows = [r for r in st.get("lines") or [] if r.get("hedge_action") == "hedge_close_25"]
    assert len(tp_rows) == 1
    assert Decimal(str(tp_rows[0]["price"])) == Decimal("0.04908")
    assert tp_rows[0]["exchange_trigger_price"] == "0.04883"


def test_p6c_automatic_bind_preserves_chart_geometry_when_exchange_rounds(monkeypatch):
    """F15-B: do not move drawing.price to exchange-rounded trigger on REAL bind."""
    from research_charts.hlm_live_real_chart_order_adapter_v1 import _sync_drawing_exchange_binding

    class _Store:
        def __init__(self, drawing):
            self._d = drawing

        def get_drawing(self, did):
            return self._d if did == drawing.drawing_id else None

        def update_drawing(self, d):
            self._d = d

        def persist_drawings(self):
            pass

        @property
        def _trp(self):
            def dc_replace(d, price=None, metadata=None):
                if price is not None:
                    d.price = price
                if metadata is not None:
                    d.metadata = metadata
                return d

            return {"dc_replace": dc_replace}

    drawing = SimpleNamespace(
        drawing_id="d-tp",
        symbol=_SYM,
        drawing_type="hline",
        price=0.04908,
        locked=False,
        metadata={},
    )
    ws = _Store(drawing)
    ws.drawings = ws
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: pytest.fail("chart price must not move when exchange rounds trigger"),
    )
    out = _sync_drawing_exchange_binding(
        ws,
        line={"sim_drawing_id": "d-tp", "hedge_action": "hedge_close_25", "live_line_ref": "close-ref"},
        preview={"symbol": _SYM},
        order_id="tp-p5",
        link=None,
        trigger="0.04883",
        hlm_exit_kind="hedge_close_25_real",
    )
    assert out.get("skipped") == "preserve_chart_geometry_for_dual_price"
    assert drawing.price == 0.04908