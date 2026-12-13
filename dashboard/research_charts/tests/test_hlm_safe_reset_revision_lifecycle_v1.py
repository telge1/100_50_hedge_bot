"""RESET SETUP — preview revision watermark, drawing purge, and frontend lifecycle (focused)."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import (  # noqa: E402
    assign_hedge_action,
    has_unresolved_exchange_hedge_binding,
    list_hedge_lines,
    should_purge_safe_reset_setup_hline,
    should_purge_sim_hedge_hline,
)
from research_charts.hlm_live_service_v1 import live_prepare, live_safe_reset_setup  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, save_preview  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

HLM_JS = REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js"
TEMPLATE = DASHBOARD_ROOT / "templates/research_charts.html"
_RESEARCH_JS = DASHBOARD_ROOT / "static/js/research/research_charts.js"
_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "hlm_canonical_setup_isolation_v1"
_CANON = "hlm-dogeusdt-baee881d"


def _tag_setup(ws, drawing_id: str, setup_id: str, **extra_meta) -> None:
    d = ws.drawings.get_drawing(drawing_id)
    meta = dict(d.metadata or {})
    meta["hedge_setup_id"] = setup_id
    meta.update(extra_meta)
    updated = ws._trp["dc_replace"](d, metadata=meta)
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()


def _seed_preview(ws, preview_root, revision: int, preview_id: str) -> dict:
    rows = [
        (_CANON, "hedge_open_50", 0.04793, "down"),
        (_CANON, "hedge_close_25", 0.04659, "down"),
        (_CANON, "re_hedge_50", 0.046, "down"),
    ]
    for setup, action, price, direction in rows:
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction)
        _tag_setup(ws, d.drawing_id, setup, owner="HLM_SIM", ownership="HLM_LIVE_PREVIEW")
    tp = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.04949, created_on_timeframe="5m")
    ws.drawings.add_drawing(tp)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=tp.drawing_id, hedge_action="initial_long_tp", trigger_direction="up")
    _tag_setup(
        ws,
        tp.drawing_id,
        f"{_CANON}-live",
        owner="HLM_LIVE_PREVIEW",
        ownership="HLM_LIVE_PREVIEW",
    )
    raw = json.loads((_FIXTURE / "preview_polluted_rev226.json").read_text(encoding="utf-8"))
    preview = deepcopy(raw)
    preview["hedge_setup_id"] = _CANON
    preview["revision"] = revision
    preview["preview_id"] = preview_id
    save_preview(preview, root=preview_root)
    return preview


@pytest.fixture
def reset_lifecycle_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    (iso["sim"] / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": _CANON}), encoding="utf-8")
    ws = reset_workspace_for_tests()
    preview = _seed_preview(ws, iso["preview"], revision=43, preview_id="hlm-prev-old-reset-test")
    return {"ws": ws, "preview_root": iso["preview"], "preview": preview}


@pytest.fixture
def gate_ok(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {
            "ok": True,
            "blockers": [],
            "long_size": "0",
            "short_size": "0",
            "open_orders_count": 0,
            "actual_exchange_writes": 0,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )


def test_safe_reset_purges_live_preview_initial_tp_and_preserves_plain_chart(reset_lifecycle_env, gate_ok):
    ws = reset_lifecycle_env["ws"]
    plain = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.05, created_on_timeframe="5m")
    ws.drawings.add_drawing(plain)
    ws.persist_drawings()
    link = ws.drawings.get_drawing(plain.drawing_id)
    assert not (link.metadata or {}).get("hedge_action")

    out = live_safe_reset_setup(
        ws,
        {
            "symbol": "DOGEUSDT",
            "confirm": True,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "close_rest_offset_pct": "0.5",
        },
    )
    assert out["ok"] is True
    assert out["discarded_preview_id"] == "hlm-prev-old-reset-test"
    assert out["removed_sim_hedge_lines"] >= 4
    assert list_hedge_lines(ws, symbol="DOGEUSDT") == []
    assert ws.drawings.get_drawing(plain.drawing_id).price == 0.05
    sid = "hlm-dogeusdt-baee881d-live"
    assert load_preview("DOGEUSDT", sid, root=reset_lifecycle_env["preview_root"]) is None


def test_safe_reset_rebuilds_preview_without_sim_startup(reset_lifecycle_env, gate_ok, monkeypatch):
    ws = reset_lifecycle_env["ws"]
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: __import__("decimal").Decimal("0.048"),
    )
    live_safe_reset_setup(
        ws,
        {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "500", "entry_type": "Market"},
    )
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.04734, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50", trigger_direction="down")
    _tag_setup(ws, d.drawing_id, _CANON, owner="HLM_LIVE_PREVIEW", ownership="HLM_LIVE_PREVIEW")
    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Market",
            "close_rest_offset_pct": "0.5",
        },
    )
    prev = prep["preview"]
    assert prev["revision"] in (1, 2)
    assert prev["preview_id"] != "hlm-prev-old-reset-test"
    assert any(l.get("hedge_action") == "hedge_open_50" for l in prev.get("action_lines") or [])


def test_unresolved_exchange_binding_blocks_safe_reset_purge():
    meta = {
        "hedge_action": "hedge_open_50",
        "hedge_setup_id": _CANON,
        "execution_status": "ACTIVE",
        "hlm_exchange_order_id": "ord-1",
    }
    assert has_unresolved_exchange_hedge_binding(meta) is True
    assert (
        should_purge_safe_reset_setup_hline(
            meta, hedge_setup_id=_CANON, symbol="DOGEUSDT", live_setup_id=f"{_CANON}-live"
        )
        is False
    )


def test_stale_active_metadata_purges_when_exchange_flat_gate():
    """2026-12-12 incident: stale ACTIVE without live binding must not block purge when gate is flat."""
    flat_gate = {
        "ok": True,
        "real_session_active": False,
        "open_orders_count": 0,
    }
    for action in ("hedge_close_25", "re_hedge_50"):
        meta = {
            "hedge_action": action,
            "hedge_setup_id": _CANON,
            "execution_status": "ACTIVE",
            "exchange_status": "ACTIVE",
        }
        assert has_unresolved_exchange_hedge_binding(meta, flat_gate=flat_gate) is False
        assert (
            should_purge_safe_reset_setup_hline(
                meta,
                hedge_setup_id=_CANON,
                symbol="DOGEUSDT",
                live_setup_id=f"{_CANON}-live",
                flat_gate=flat_gate,
            )
            is True
        )


def test_unresolved_binding_still_blocks_when_real_session_active():
    meta = {
        "hedge_action": "hedge_close_25",
        "execution_status": "ACTIVE",
    }
    flat_gate = {
        "ok": True,
        "real_session_active": True,
        "open_orders_count": 0,
    }
    assert has_unresolved_exchange_hedge_binding(meta, flat_gate=flat_gate) is True


def test_sim_reset_purge_unchanged_for_live_preview_owner():
    meta = {
        "hedge_action": "hedge_open_50",
        "owner": "HLM_LIVE_PREVIEW",
        "ownership": "HLM_LIVE_PREVIEW",
        "hedge_setup_id": f"{_CANON}-live",
    }
    assert should_purge_sim_hedge_hline(meta, hedge_setup_id=_CANON, symbol="DOGEUSDT") is False
    assert (
        should_purge_safe_reset_setup_hline(
            meta, hedge_setup_id=_CANON, symbol="DOGEUSDT", live_setup_id=f"{_CANON}-live"
        )
        is True
    )


def test_frontend_lifecycle_source_contract():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "invalidateLivePreviewClientState" in text
    assert "livePreviewResponseStale" in text
    assert "clearTradingBoxAfterReset" in text
    assert "discarded_preview_id" in text
    assert "setup_reset_epoch" in text
    assert 'phase: "stale_preview_response_ignored"' in text
    assert 'phase: "stale_revision_ignored"' not in text
    stale_chunk = text.split('phase: "stale_preview_response_ignored"')[0]
    assert stale_chunk.rfind("applyCanonicalSyncStatus(epoch, \"ok\")") < stale_chunk.rfind(
        "livePreviewResponseStale"
    )


def test_cache_delivery_bumped_for_reset_setup_fix():
    html = TEMPLATE.read_text(encoding="utf-8")
    js = _RESEARCH_JS.read_text(encoding="utf-8")
    hlm_token = "hlm-stale-revision-render-guard-20261213"
    rc_token = "hlm-close-rest-drag-epoch-fix-20261213"
    assert f"research_charts.js?v={rc_token}" in html
    assert f"hlm_hedge_manager_v1.js?v={hlm_token}" in html
    assert f'const ASSET_V = "{rc_token}"' in js
    assert "mergeHlmPreparedDrawingOverlayAuthority" in js


def test_render_live_preview_state_rejects_stale_before_paint():
    text = HLM_JS.read_text(encoding="utf-8")
    start = text.index("function renderLivePreviewState")
    chunk = text[start : start + 1200]
    assert "revisionAccepted" in chunk
    assert "if (!revisionAccepted)" in chunk
    assert chunk.index("if (!revisionAccepted)") < chunk.index("sec.hidden = false")


def test_gate_still_blocks_reset(reset_lifecycle_env, monkeypatch):
    ws = reset_lifecycle_env["ws"]
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {"ok": False, "blockers": ["exchange:open_orders_present"]},
    )
    with pytest.raises(HlmHedgeValidationError, match="blocked"):
        live_safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True})