"""Post–RESET SETUP first LIVE chart assign (preview bootstrap + epoch guards)."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, hlm_status  # noqa: E402
from research_charts.hlm_live_setup_reset_state_v1 import (  # noqa: E402
    load_setup_reset_state,
    record_setup_reset_state,
)
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import (  # noqa: E402
    merge_drawing_assign_into_preview,
    real_chart_assign,
)
from research_charts.hlm_live_service_v1 import live_safe_reset_setup  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}
_CANON = "hlm-dogeusdt-baee881d"
_SID = f"{_CANON}-live"


@pytest.fixture
def post_reset_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    state_dir = tmp_path / "setup_reset_state"
    arch = tmp_path / "arch"
    monkeypatch.setenv("HLM_LIVE_SETUP_RESET_STATE_DIR", str(state_dir))
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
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
        lambda: arch,
    )
    (iso["sim"] / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": _CANON}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    monkeypatch.setattr(
        ws,
        "snapshot",
        lambda: {"drawings_version": 0, "hlm": {"symbol": "DOGEUSDT", "lines": []}},
    )
    return {"ws": ws, "preview_root": iso["preview"], "state_dir": state_dir}


def _reset(post_reset_env) -> dict:
    ws = post_reset_env["ws"]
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
    assert load_preview("DOGEUSDT", _SID, root=post_reset_env["preview_root"]) is None
    assert out.get("setup_reset_epoch")
    st = load_setup_reset_state("DOGEUSDT", _SID)
    assert st is not None
    assert st.get("reset_complete") is True
    assert st.get("setup_reset_epoch") == out["setup_reset_epoch"]
    return out


def _hline_assign(
    ws,
    *,
    action: str,
    price: float,
    direction: str = "down",
    lane: str = "live",
    setup_reset_epoch: str | None = None,
):
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_body = {"setup_reset_epoch": setup_reset_epoch} if setup_reset_epoch else {}
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=action,
        trigger_direction=direction,
        drawing_lane=lane,
        assign_body=assign_body,
    )
    ws.persist_drawings()
    return d


def _chart_assign(env, reset_out: dict, drawing_id: str, hedge_action: str, **extra):
    body = {
        "symbol": "DOGEUSDT",
        "drawing_id": drawing_id,
        "hedge_action": hedge_action,
        "trigger_direction": "down",
        "planned_long_qty": "500",
        "entry_type": "Market",
        "close_rest_offset_pct": "0.5",
        "setup_reset_epoch": reset_out["setup_reset_epoch"],
    }
    body.update(extra)
    return real_chart_assign(env["ws"], body, preview_root=env["preview_root"])


def test_merge_drawing_assign_without_preview_reproduces_no_live_preview(post_reset_env):
    """Isolated merge path still fails closed when preview file is absent."""
    reset_out = _reset(post_reset_env)
    ws = post_reset_env["ws"]
    d = _hline_assign(
        ws,
        action="hedge_open_50",
        price=0.048,
        setup_reset_epoch=reset_out["setup_reset_epoch"],
    )
    with pytest.raises(HlmHedgeValidationError, match="no live preview"):
        merge_drawing_assign_into_preview(
            ws,
            symbol="DOGEUSDT",
            live_setup_id=_SID,
            drawing_id=d.drawing_id,
            hedge_action="hedge_open_50",
            trigger_direction="down",
            preview_root=post_reset_env["preview_root"],
        )
    del reset_out


def test_post_reset_first_chart_assign_bootstraps_preview(post_reset_env):
    reset_out = _reset(post_reset_env)
    ws = post_reset_env["ws"]
    d = _hline_assign(ws, action="hedge_open_50", price=0.04874, setup_reset_epoch=reset_out["setup_reset_epoch"])
    out = _chart_assign(post_reset_env, reset_out, d.drawing_id, "hedge_open_50")
    assert out.get("ok") is True
    assert out.get("preview_bootstrapped") is True
    prev = load_preview("DOGEUSDT", _SID, root=post_reset_env["preview_root"])
    assert prev is not None
    assert prev.get("live_setup_id") == _SID
    assert prev.get("hedge_setup_id") == _CANON
    assert int(prev.get("revision") or 0) >= 1
    assert prev["strategy"]["planned_long_qty"] == "500"
    lines = prev.get("action_lines") or []
    assert any(
        str(r.get("sim_drawing_id")) == d.drawing_id and r.get("hedge_action") == "hedge_open_50" for r in lines
    )
    drow = ws.drawings.get_drawing(d.drawing_id)
    assert (drow.metadata or {}).get("hedge_action") == "hedge_open_50"


def test_post_reset_prepared_local_assignment_roles_in_order(post_reset_env):
    reset_out = _reset(post_reset_env)
    ws = post_reset_env["ws"]
    epoch = reset_out["setup_reset_epoch"]
    d_open = _hline_assign(ws, action="hedge_open_50", price=0.04874, setup_reset_epoch=epoch)
    out_open = _chart_assign(post_reset_env, reset_out, d_open.drawing_id, "hedge_open_50")
    assert out_open.get("ok") is True

    d_close = _hline_assign(ws, action="hedge_close_25", price=0.0485, direction="down", setup_reset_epoch=epoch)
    out_close = _chart_assign(post_reset_env, reset_out, d_close.drawing_id, "hedge_close_25")
    assert out_close.get("ok") is True
    assert out_close.get("preview_bootstrapped") is False

    d_re = _hline_assign(ws, action="re_hedge_50", price=0.0482, setup_reset_epoch=epoch)
    out_re = _chart_assign(post_reset_env, reset_out, d_re.drawing_id, "re_hedge_50")
    assert out_re.get("ok") is True

    prev = load_preview("DOGEUSDT", _SID, root=post_reset_env["preview_root"])
    actions = {str(r.get("hedge_action")) for r in (prev.get("action_lines") or [])}
    assert {"hedge_open_50", "hedge_close_25", "re_hedge_50"}.issubset(actions)
    assert prev.get("live_setup_id") == _SID
    assert int(prev.get("revision") or 0) >= 3


def test_stale_setup_reset_epoch_rejected(post_reset_env):
    reset_out = _reset(post_reset_env)
    ws = post_reset_env["ws"]
    d = _hline_assign(
        ws,
        action="hedge_open_50",
        price=0.048,
        setup_reset_epoch=reset_out["setup_reset_epoch"],
    )
    with pytest.raises(HlmHedgeValidationError, match="stale setup_reset_epoch"):
        _chart_assign(post_reset_env, reset_out, d.drawing_id, "hedge_open_50", setup_reset_epoch="1970-01-01T000000Z")


def test_concurrent_chart_assign_initialization(post_reset_env):
    reset_out = _reset(post_reset_env)
    ws = post_reset_env["ws"]
    d = _hline_assign(
        ws,
        action="hedge_open_50",
        price=0.0481,
        setup_reset_epoch=reset_out["setup_reset_epoch"],
    )
    errors: list[str] = []
    results: list[dict] = []

    def _run():
        try:
            results.append(_chart_assign(post_reset_env, reset_out, d.drawing_id, "hedge_open_50"))
        except Exception as exc:
            errors.append(str(exc))

    threads = [threading.Thread(target=_run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(results) == 2
    assert all(r.get("ok") is True for r in results)
    prev = load_preview("DOGEUSDT", _SID, root=post_reset_env["preview_root"])
    assert len([r for r in (prev.get("action_lines") or []) if r.get("sim_drawing_id") == d.drawing_id]) == 1


def test_hlm_status_exposes_authoritative_epoch_after_reset(post_reset_env):
    reset_out = _reset(post_reset_env)
    ws = post_reset_env["ws"]
    st = hlm_status(ws, symbol="DOGEUSDT")
    auth = st.get("live_setup_reset_authority") or {}
    assert auth.get("reset_complete") is True
    assert auth.get("setup_reset_epoch") == reset_out["setup_reset_epoch"]
    assert auth.get("live_setup_id") == _SID


def test_stale_hedge_assign_rejected_before_persist(post_reset_env):
    reset_out = _reset(post_reset_env)
    ws = post_reset_env["ws"]
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.048, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    with pytest.raises(HlmHedgeValidationError, match="stale setup_reset_epoch"):
        assign_hedge_action(
            ws,
            drawing_id=d.drawing_id,
            hedge_action="hedge_open_50",
            trigger_direction="down",
            drawing_lane="live",
            assign_body={"setup_reset_epoch": "1970-01-01T000000Z"},
        )
    row = ws.drawings.get_drawing(d.drawing_id)
    assert not (dict(row.metadata or {}).get("hedge_action"))


def test_missing_epoch_hedge_assign_rejected_after_reset(post_reset_env):
    _reset(post_reset_env)
    ws = post_reset_env["ws"]
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.048, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    with pytest.raises(HlmHedgeValidationError, match="setup_reset_epoch required"):
        assign_hedge_action(
            ws,
            drawing_id=d.drawing_id,
            hedge_action="hedge_open_50",
            trigger_direction="down",
            drawing_lane="live",
            assign_body={},
        )


def test_setup_reset_in_progress_blocks_live_assign(post_reset_env):
    record_setup_reset_state(
        "DOGEUSDT",
        _SID,
        setup_reset_epoch="2026-12-13T120000Z",
        reset_complete=False,
    )
    ws = post_reset_env["ws"]
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.048, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    with pytest.raises(HlmHedgeValidationError, match="setup_reset_in_progress"):
        assign_hedge_action(
            ws,
            drawing_id=d.drawing_id,
            hedge_action="hedge_open_50",
            trigger_direction="down",
            drawing_lane="live",
            assign_body={"setup_reset_epoch": "2026-12-13T120000Z"},
        )


def test_reset_fails_closed_when_final_epoch_record_fails(post_reset_env, monkeypatch):
    ws = post_reset_env["ws"]
    import research_charts.hlm_live_setup_reset_state_v1 as reset_state_mod

    real_record = reset_state_mod.record_setup_reset_state

    def _recording_record(*args, **kwargs):
        if bool(kwargs.get("reset_complete", True)):
            raise OSError("simulated persist failure")
        return real_record(*args, **kwargs)

    monkeypatch.setattr(reset_state_mod, "record_setup_reset_state", _recording_record)
    with pytest.raises(HlmHedgeValidationError, match="setup_reset_state_persist_failed"):
        live_safe_reset_setup(
            ws,
            {
                "symbol": "DOGEUSDT",
                "confirm": True,
                "planned_long_qty": "500",
                "entry_type": "Market",
            },
        )
    st = load_setup_reset_state("DOGEUSDT", _SID)
    assert st is not None
    assert st.get("reset_complete") is False