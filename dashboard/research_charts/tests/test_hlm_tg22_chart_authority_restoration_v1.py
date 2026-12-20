"""TG22 — planned LIVE hedge lines during REAL + initial LONG TP chart authority."""

from __future__ import annotations

import json
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path
from shutil import which
from types import SimpleNamespace
import pytest
from research_charts.hlm_hedge_schema_v1 import build_hedge_metadata
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, list_hedge_lines
from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP, resolve_preview_drag_target
from research_charts.hlm_live_entry_preparation_v1 import validate_hedge_config
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_initial_long_tp_amend_preflight_v1 import confirmed_initial_long_tp_trigger_revert
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_live_preview_strategy_editable_v1 import (
    build_preview_strategy_editable_payload,
    initial_long_tp_exchange_amend_editable,
    partial_tp_preview_strategy_editable,
    rehedge_preview_strategy_editable,
)
from research_charts.hlm_live_preview_sync_v1 import persist_confirmed_initial_long_tp_to_preview_and_chart
from research_charts.hlm_live_service_v1 import live_prepare
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests

_SYM = "DOGEUSDT"
_REG = "hlm-tg22"
_LIVE = f"{_REG}-live"
_TG22_LIVE = "hlm-dogeusdt-baee881d-live"
_TG22_BASE = "hlm-dogeusdt-baee881d"
_ITP_DRAW = "d-54972a09f23f"

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
RESEARCH_CHARTS_JS = DASHBOARD_ROOT / "static" / "js" / "research" / "research_charts.js"
_NODE = which("node")

_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}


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


def _production_shaped_tg22_preview(*, itp_drawing_id: str = _ITP_DRAW) -> dict:
    """TG22-class LIVE preview: three action_lines; initial LONG TP on strategy + chart_line_unified."""
    return {
        "symbol": _SYM,
        "live_setup_id": _TG22_LIVE,
        "hedge_setup_id": _TG22_BASE,
        "revision": 9,
        "strategy": {
            "initial_long_tp_price": "0.04971",
            "preparation_mode": "full_hedge",
            "planned_long_qty": "500",
            "entry_type": "Market",
        },
        "action_lines": [
            {
                "live_line_ref": "L-hedge",
                "sim_drawing_id": "d-hedge-open",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04943",
            },
            {
                "live_line_ref": "L-partial",
                "sim_drawing_id": "d-partial",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04850",
            },
            {
                "live_line_ref": "L-rehedge",
                "sim_drawing_id": "d-rehedge",
                "hedge_action": "re_hedge_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04800",
            },
        ],
        "chart_line_unified": {
            "hedge_action": "initial_long_tp",
            "drawing_id": itp_drawing_id,
            "trigger_price_exchange": "0.04971",
        },
    }


def _extract_preview_strategy_editable_block() -> str:
    src = RESEARCH_CHARTS_JS.read_text(encoding="utf-8")

    def _slice(start_marker: str, end_marker: str) -> str:
        start = src.index(start_marker)
        end = src.index(end_marker, start)
        return src[start:end]

    return (
        _slice("function buildHlmHedgeBindingFromWindow(", "function hasRealPartialTpOrderBound()")
        + _slice("function resolveHedgeActionForPreviewDrag(", "function realPartialTpExitOverlayId(")
    )


def _run_node_initial_tp_route(cases: list[dict]) -> subprocess.CompletedProcess[str]:
    body = _extract_preview_strategy_editable_block()
    cases_js = json.dumps(cases)
    script = f"""
function initialTpExchangeAmendDrag(data, sym) {{
  const livePreviewDrag = true;
  const hedgeActionPreview = resolveHedgeActionForPreviewDrag(data);
  const dragMetaEarly = (data && data.metadata) || {{}};
  return (
    livePreviewDrag &&
    hedgeActionPreview === "initial_long_tp" &&
    window.__HLM_REAL_SESSION_ACTIVE === true &&
    window.__HLM_DYNAMIC_EXITS_ARMED !== true &&
    realSessionIdentityMatchesDrag(sym) &&
    previewStrategyPreSubmitEditable("initial_long_tp", sym, dragMetaEarly)
  );
}}
{body}
const cases = {cases_js};
for (const c of cases) {{
  const win = c.win || {{}};
  win.__HLM_LIVE_LAST_PREVIEW = c.preview;
  globalThis.window = win;
  const got = initialTpExchangeAmendDrag(c.data, c.sym);
  const want = !!c.want;
  if (got !== want) {{
    console.error(JSON.stringify({{ case: c.name, got, want }}));
    process.exit(1);
  }}
}}
console.log("tg22_initial_tp_route_cases_pass:", cases.length);
"""
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False) as f:
        f.write(script)
        path = f.name
    try:
        return subprocess.run([_NODE, path], capture_output=True, text=True, check=False)
    finally:
        Path(path).unlink(missing_ok=True)


@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_frontend_initial_tp_routes_under_hedge_bound_real_production_preview():
    """Initial TP pointer policy with TG22-shaped preview (3 action_lines, ILTP on chart_line_unified)."""
    preview = _production_shaped_tg22_preview()
    proc = _run_node_initial_tp_route(
        [
            {
                "name": "hedge_bound_real_initial_tp_amend",
                "sym": _SYM,
                "preview": preview,
                "data": {
                    "metadata": {
                        "hedge_action": "initial_long_tp",
                        "drawing_id": _ITP_DRAW,
                        "sim_drawing_id": _ITP_DRAW,
                    }
                },
                "win": {
                    "__HLM_REAL_SESSION_ACTIVE": True,
                    "__HLM_DYNAMIC_EXITS_ARMED": False,
                    "__HLM_REAL_HEDGE_ORDER_ID": "ab827cd0-oid",
                    "__HLM_REAL_HEDGE_LIVE_LINE_REF": "live-hedge-ref",
                    "__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE": True,
                    "__HLM_REAL_SESSION_IDENTITY": {
                        "symbol": _SYM,
                        "live_setup_id": _TG22_LIVE,
                        "trade_generation": 22,
                    },
                    "__HLM_LAST_REAL_STATE_SESSION": {
                        "live_setup_id": _TG22_LIVE,
                        "trade_generation": 22,
                    },
                    "__HLM_PREVIEW_STRATEGY_EDITABLE": {
                        "live_setup_id": _TG22_LIVE,
                        "trade_generation": 22,
                        "initial_long_tp": True,
                    },
                },
                "want": True,
            },
            {
                "name": "hedge_bound_blocks_without_chart_line_unified_match",
                "sym": _SYM,
                "preview": preview,
                "data": {
                    "metadata": {
                        "hedge_action": "initial_long_tp",
                        "drawing_id": "d-wrong",
                        "sim_drawing_id": "d-wrong",
                    }
                },
                "win": {
                    "__HLM_REAL_SESSION_ACTIVE": True,
                    "__HLM_REAL_HEDGE_ORDER_ID": "oid",
                    "__HLM_REAL_HEDGE_LIVE_LINE_REF": "ref",
                    "__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE": True,
                    "__HLM_REAL_SESSION_IDENTITY": {
                        "symbol": _SYM,
                        "live_setup_id": _TG22_LIVE,
                        "trade_generation": 22,
                    },
                    "__HLM_LAST_REAL_STATE_SESSION": {
                        "live_setup_id": _TG22_LIVE,
                        "trade_generation": 22,
                    },
                    "__HLM_PREVIEW_STRATEGY_EDITABLE": {
                        "live_setup_id": _TG22_LIVE,
                        "trade_generation": 22,
                    },
                },
                "want": False,
            },
        ]
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_hedge_bound_real_initial_tp_drag_uses_operator_amend_adapter(monkeypatch, tmp_path):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol=_SYM, price=0.04971, created_on_timeframe="5m")
    d = ws._trp["dc_replace"](d, drawing_id=_ITP_DRAW)
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=_ITP_DRAW,
        hedge_action="initial_long_tp",
        trigger_direction="up",
        drawing_lane="live",
    )
    ws.persist_drawings()
    draw_meta = dict(ws.drawings.get_drawing(_ITP_DRAW).metadata or {})
    live_sid = str(draw_meta.get("hedge_setup_id") or _TG22_LIVE)
    preview = _production_shaped_tg22_preview()
    preview["live_setup_id"] = live_sid
    preview["hedge_setup_id"] = live_sid.replace("-live", "")
    sess_doc = {
        "symbol": _SYM,
        "live_setup_id": live_sid,
        "real_session_active": True,
        "trade_generation": 22,
        "exit_legs": {
            "long_tp": {
                "exchange_confirmed_price": "0.04971",
                "confirmation_status": "exchange_confirmed",
            }
        },
    }
    operator_calls: list = []

    def _operator_amend(**kwargs):
        operator_calls.append(kwargs)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "adapter": "initial_long_tp_operator",
            "confirmed_price": "0.04965",
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda sym, sid: sym == _SYM and sid == live_sid,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_p6_real_gate_v1.real_execution_armed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: dict(sess_doc),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.execute_initial_long_tp_operator_amend",
        _operator_amend,
    )
    out = preview_drag_update_price(
        ws,
        preview,
        {
            "symbol": _SYM,
            "live_setup_id": live_sid,
            "sim_drawing_id": _ITP_DRAW,
            "trigger_price": "0.04965",
            "revision": preview["revision"],
        },
        preview_root=iso["preview"],
    )
    assert out.get("ok") is True
    assert operator_calls, "expected trading-stop operator amend"
    cr = out.get("cancel_replace_plan") or {}
    assert cr.get("initial_long_tp_operator", {}).get("adapter") == "initial_long_tp_operator"
    assert int(cr.get("actual_exchange_writes") or 0) == 1


@pytest.fixture
def tg22_flat_template_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "flat")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    ws = reset_workspace_for_tests()
    monkeypatch.setattr("research_charts.workspace_session.get_workspace", lambda: ws)
    ids: dict[str, str] = {}

    def _hline(action: str, price: float, direction: str) -> str:
        d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(
            ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction, drawing_lane="live"
        )
        ws.persist_drawings()
        ids[action] = d.drawing_id
        return d.drawing_id

    _hline("initial_long_tp", 0.04452, "up")
    _hline("hedge_open_50", 0.04532, "down")
    _hline("hedge_close_25", 0.04475, "down")
    _hline("re_hedge_50", 0.04407, "down")
    iso["ws"] = ws
    iso["ids"] = ids
    return iso


def test_post_flat_reconcile_four_strategy_lines_visible_editable_start_ready(
    tg22_flat_template_env, monkeypatch
):
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.04600"),
    )
    ws = tg22_flat_template_env["ws"]
    ids = tg22_flat_template_env["ids"]
    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04650",
            "force_refresh": False,
        },
    )
    preview = prep["preview"]
    sid = str(preview["live_setup_id"])
    assert len(preview.get("action_lines") or []) == 3
    assert preview["strategy"].get("initial_long_tp_price") == "0.04452"
    clu = dict(preview.get("chart_line_unified") or {})
    clu.setdefault("hedge_action", "initial_long_tp")
    clu.setdefault("drawing_id", ids["initial_long_tp"])
    clu.setdefault("trigger_price_exchange", preview["strategy"]["initial_long_tp_price"])
    preview["chart_line_unified"] = clu

    flat_doc = {
        "symbol": _SYM,
        "live_setup_id": sid,
        "real_session_active": False,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_submit_inflight": False,
        "entry_amend_inflight": False,
        "pending_entry_session_active": False,
    }
    editable = build_preview_strategy_editable_payload(flat_doc, preview, symbol=_SYM, live_setup_id=sid)
    assert editable["hedge_close_25"] is True
    assert editable["re_hedge_50"] is True
    assert editable["initial_long_tp"] is True
    assert partial_tp_preview_strategy_editable(flat_doc, preview)
    assert rehedge_preview_strategy_editable(flat_doc, preview)
    assert initial_long_tp_exchange_amend_editable(flat_doc, preview)

    from research_charts.hlm_hedge_schema_v1 import is_hedge_hline_metadata

    hlines = [
        d
        for d in ws.drawings.get_drawings(_SYM, include_hidden=True)
        if d.drawing_type == "hline" and is_hedge_hline_metadata(dict(d.metadata or {}))
    ]
    chart_actions = {str((d.metadata or {}).get("hedge_action") or "") for d in hlines}
    assert chart_actions == {
        "initial_long_tp",
        "hedge_open_50",
        "hedge_close_25",
        "re_hedge_50",
    }

    def _sim_id(action: str) -> str:
        if action == "initial_long_tp":
            return ids["initial_long_tp"]
        for ln in preview.get("action_lines") or []:
            if ln.get("hedge_action") == action:
                return str(ln["sim_drawing_id"])
        raise AssertionError(action)

    rev = int(preview["revision"])
    drag_specs = [
        ("hedge_open_50", "0.04540"),
        ("hedge_close_25", "0.04480"),
        ("re_hedge_50", "0.04410"),
        ("initial_long_tp", "0.04460"),
    ]
    for action, px in drag_specs:
        out = preview_drag_update_price(
            ws,
            preview,
            {
                "symbol": _SYM,
                "live_setup_id": sid,
                "sim_drawing_id": _sim_id(action),
                "trigger_price": px,
                "revision": rev,
            },
            preview_root=tg22_flat_template_env["preview"],
        )
        assert out.get("ok") is True, (action, out)
        preview = out["preview"]
        rev = int(preview["revision"])

    ok, reasons = validate_hedge_config(preview, require_full_hedge_strategy_legs=True)
    assert ok, reasons
    assert preview.get("execution_locked") is True
    blockers = (prep.get("validation") or {}).get("exchange_blockers") or []
    assert "PREVIEW_SIM_SYNC_STALE" not in blockers