"""SAFE RESET SETUP v2 regressions: session root default, scoped faults, flat inactive reset."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2] / "dashboard"
sys.path.insert(0, str(DASHBOARD_ROOT.parent))
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, list_hedge_lines  # noqa: E402
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, save_preview  # noqa: E402
from research_charts.hlm_safe_reset_setup_v1 import assess_safe_reset_flat_gate, safe_reset_setup  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.hlm_worker_status_v1 import save_worker_status  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_CANON = "hlm-dogeusdt-baee881d"
_LIVE = f"{_CANON}-live"


def _patch_flat_exchange(monkeypatch) -> None:
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._live_exchange_gate_reads_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )


def _ready_worker(**extra) -> None:
    payload = {
        "worker_online": True,
        "hlm_execution_status": "FAULT",
        "last_execution_fault": {"live_setup_id": "hlm-other-setup-live", "message": "unrelated"},
        "ws": {"connected": True, "authenticated": True},
        "setup_state": {
            "hlm-other-setup-live": {"execution_fault": {"stage": "test", "message": "other sid"}},
        },
    }
    payload.update(extra)
    save_worker_status(payload)


@pytest.fixture
def reset_v2_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        "/home/telgenbuescher/projects/pools+ob+delta_bot",
    )
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    (iso["sim"] / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": _CANON}), encoding="utf-8")
    ws = reset_workspace_for_tests()
    return {"ws": ws, **iso}


def test_load_real_session_without_root_does_not_raise_runtime_error(monkeypatch):
    monkeypatch.delenv("HLM_LIVE_REAL_EXEC_DATA_DIR", raising=False)
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports

    _wire_persistence_runtime_ports()
    doc = load_real_session("DOGEUSDT", _LIVE)
    assert doc is None or isinstance(doc, dict)


def test_assess_gate_ignores_unrelated_setup_execution_fault(reset_v2_env, monkeypatch):
    _patch_flat_exchange(monkeypatch)
    _ready_worker()
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert "worker:execution_fault" not in (gate.get("blockers") or [])
    assert gate.get("ok") is True


def test_assess_gate_allows_real_session_active_when_exchange_flat(reset_v2_env, monkeypatch):
    _patch_flat_exchange(monkeypatch)
    _ready_worker()
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": _LIVE,
            "real_session_active": True,
            "order_map": {"x": 1},
            "entry_submit_status": "SUBMITTED",
        }
    )
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert "session:real_session_active" not in (gate.get("blockers") or [])
    assert gate.get("ok") is True


def _seed_draft_hedge_lines(ws) -> list[str]:
    actions = [
        ("hedge_open_50", 0.04786),
        ("hedge_close_25", 0.04778),
        ("re_hedge_50", 0.04771),
    ]
    ids: list[str] = []
    for action, price in actions:
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction="down")
        meta = dict(ws.drawings.get_drawing(d.drawing_id).metadata or {})
        meta["hedge_setup_id"] = _CANON
        updated = ws._trp["dc_replace"](ws.drawings.get_drawing(d.drawing_id), metadata=meta)
        ws.drawings.update_drawing(updated)
        ws.persist_drawings()
        ids.append(d.drawing_id)
    return ids


def test_safe_reset_flat_inactive_clears_session_purges_draft_lines(reset_v2_env, monkeypatch, tmp_path):
    iso = reset_v2_env
    ws = iso["ws"]
    _patch_flat_exchange(monkeypatch)
    _ready_worker()
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": _LIVE,
            "trade_generation": 1,
            "real_session_active": True,
            "order_map": {
                "live-entry": {
                    "order_id": "entry-oid",
                    "order_link_id": "h:test:entry:g1",
                    "exchange_status": "Filled",
                }
            },
            "entry_submit_status": "ORDER_CONFIRMED",
        }
    )
    save_preview(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": _LIVE,
            "preview_id": "p-flat-reset",
            "strategy": {"planned_long_qty": "500"},
            "action_lines": [],
        },
        root=iso["preview"],
    )
    _seed_draft_hedge_lines(ws)
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )

    out = safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "500"})
    assert out["ok"] is True
    assert out["preview_discarded"] is True
    assert out["removed_sim_hedge_lines"] >= 3
    assert load_preview("DOGEUSDT", _LIVE, root=iso["preview"]) is None
    assert len(list_hedge_lines(ws, symbol="DOGEUSDT")) == 0

    cleared = load_real_session("DOGEUSDT", _LIVE)
    assert cleared is not None
    assert cleared.get("real_session_active") is False
    assert cleared.get("entry_submit_status") == "ENTRY_POSITION_FLAT_RECONCILED"
    assert cleared.get("order_map") == {}


@pytest.mark.parametrize(
    "positions,orders",
    [
        ({"ok": True, "long": [{"size": "10"}], "short": []}, {"ok": True, "orders": []}),
        ({"ok": True, "long": [], "short": []}, {"ok": True, "orders": [{"id": "1"}]}),
    ],
)
def test_safe_reset_fail_closed_when_exchange_not_flat(
    reset_v2_env, monkeypatch, positions, orders
):
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._live_exchange_gate_reads_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: positions,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: orders,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    _ready_worker()
    ws = reset_v2_env["ws"]
    with pytest.raises(HlmHedgeValidationError, match="blocked"):
        safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True})