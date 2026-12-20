"""TG22 — planned LIVE hedge lines during REAL + initial LONG TP chart authority."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from research_charts.hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from research_charts.hlm_hedge_schema_v1 import build_hedge_metadata
from research_charts.hlm_hedge_service_v1 import list_hedge_lines
from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP, resolve_preview_drag_target
from research_charts.hlm_live_initial_long_tp_amend_preflight_v1 import confirmed_initial_long_tp_trigger_revert
from research_charts.hlm_live_preview_strategy_editable_v1 import initial_long_tp_exchange_amend_editable
from research_charts.hlm_live_preview_sync_v1 import persist_confirmed_initial_long_tp_to_preview_and_chart

_SYM = "DOGEUSDT"
_REG = "hlm-tg22"
_LIVE = f"{_REG}-live"


class _DrawingStore:
    def __init__(self, drawings: list) -> None:
        self._by_id = {d.drawing_id: d for d in drawings}

    def __contains__(self, drawing_id: object) -> bool:
        return drawing_id in self._by_id

    def get_drawings(self, symbol: str, include_hidden: bool = True):
        return [d for d in self._by_id.values() if d.symbol == symbol]

    def get_drawing(self, drawing_id: str):
        return self._by_id.get(drawing_id)


def _live_planned_partial_tp_line():
    meta = build_hedge_metadata(
        hedge_action="hedge_close_25",
        trigger_direction="down",
        hedge_setup_id=_LIVE,
    )
    meta["owner"] = HLM_LIVE_PREVIEW_OWNERSHIP
    meta["armed"] = True
    return SimpleNamespace(
        drawing_id="d-partial-live",
        symbol=_SYM,
        drawing_type="hline",
        price=0.04850,
        metadata=meta,
    )


def test_list_hedge_lines_uses_live_lane_setup_during_real(monkeypatch):
    drawing = _live_planned_partial_tp_line()
    ws = SimpleNamespace(drawings=_DrawingStore([drawing]))
    preview = {"symbol": _SYM, "live_setup_id": _LIVE, "action_lines": []}
    monkeypatch.setattr(
        "research_charts.hlm_setup_lane_v1.active_setup_id_for_sim_lane",
        lambda _s: _REG,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.live_setup_id_from_hedge",
        lambda _s: _LIVE,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: preview,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1._load_real_session_doc_for_preview",
        lambda *a, **k: {"real_session_active": True, "live_setup_id": _LIVE},
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_overlay_exclusivity_v1.sim_hline_suppressed_for_canonical_real",
        lambda *a, **k: False,
    )
    rows = list_hedge_lines(ws, symbol=_SYM)
    assert len(rows) == 1
    assert rows[0]["hedge_action"] == "hedge_close_25"
    assert rows[0]["hedge_setup_id"] == _LIVE


def test_persist_confirmed_initial_long_tp_aligns_stale_chart_to_exchange(monkeypatch):
    drawing = SimpleNamespace(
        drawing_id="d-init-tp",
        symbol=_SYM,
        drawing_type="hline",
        price=0.06900,
        locked=False,
        metadata=build_hedge_metadata(
            hedge_action="initial_long_tp",
            trigger_direction="up",
            hedge_setup_id=_LIVE,
        ),
    )
    ws = SimpleNamespace(drawings=_DrawingStore([drawing]))
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 3,
        "strategy": {"initial_long_tp_price": "0.06900"},
        "chart_line_unified": {
            "hedge_action": "initial_long_tp",
            "drawing_id": "d-init-tp",
            "trigger_price_exchange": "0.06900",
        },
    }
    sess = {
        "real_session_active": True,
        "live_setup_id": _LIVE,
        "exit_legs": {
            "long_tp": {
                "exchange_confirmed_price": "0.07000",
                "confirmed_price": "0.07000",
                "confirmation_status": "exchange_confirmed",
            }
        },
    }

    def _sync_chart(session, *, drawing_id, symbol, price_exchange):
        d = session.drawings.get_drawing(drawing_id)
        d.price = float(price_exchange)
        return {"ok": True, "drawing_id": drawing_id}

    saved: list = []
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        _sync_chart,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.save_preview",
        lambda doc, **k: saved.append(dict(doc)),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.resolve_live_preview_dir",
        lambda: "/tmp/tg22-preview",
    )
    out = persist_confirmed_initial_long_tp_to_preview_and_chart(
        session_doc=sess, preview=preview, workspace=ws
    )
    assert out.get("ok") is True
    assert Decimal(str(drawing.price)) == Decimal("0.07000")
    assert preview["strategy"]["initial_long_tp_price"] == "0.07000"
    assert saved and saved[-1]["strategy"]["initial_long_tp_price"] == "0.07000"


def test_initial_long_tp_in_action_lines_resolves_to_trading_stop_kind():
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "strategy": {"initial_long_tp_price": "0.07000"},
        "action_lines": [
            {
                "hedge_action": "initial_long_tp",
                "sim_drawing_id": "d-init-tp",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.07000",
            }
        ],
    }
    meta = build_hedge_metadata(
        hedge_action="initial_long_tp",
        trigger_direction="up",
        hedge_setup_id=_LIVE,
    )
    meta["owner"] = HLM_LIVE_PREVIEW_OWNERSHIP
    drawing = SimpleNamespace(
        drawing_id="d-init-tp",
        symbol=_SYM,
        drawing_type="hline",
        price=0.07,
        metadata=meta,
    )
    ws = SimpleNamespace(drawings=_DrawingStore([drawing]))
    target = resolve_preview_drag_target(ws, preview, {"sim_drawing_id": "d-init-tp"})
    assert target["kind"] == "initial_long_tp"
    assert target["hedge_action"] == "initial_long_tp"


def test_confirmed_initial_long_tp_trigger_revert_prefers_exit_leg():
    sess = {
        "exit_legs": {
            "long_tp": {
                "exchange_confirmed_price": "0.07050",
                "confirmation_status": "exchange_confirmed",
            }
        }
    }
    preview = {"strategy": {"initial_long_tp_price": "0.06900"}}
    assert confirmed_initial_long_tp_trigger_revert(sess, preview) == "0.07050"


def test_initial_long_tp_exchange_amend_editable_requires_chart_line_unified():
    sess = {
        "real_session_active": True,
        "exit_legs": {
            "long_tp": {
                "exchange_confirmed_price": "0.07",
                "confirmation_status": "exchange_confirmed",
            }
        },
    }
    preview = {
        "chart_line_unified": {
            "hedge_action": "initial_long_tp",
            "drawing_id": "d-tp",
        }
    }
    assert initial_long_tp_exchange_amend_editable(sess, preview) is True
    assert initial_long_tp_exchange_amend_editable(sess, {"chart_line_unified": {}}) is False