"""TG38 — pre-start chart assignment, drag, Trading Box, START readiness (167a86cc baseline + T1).

Worker preview revision-loss cases document outstanding TG36 R1 defects (blind save_preview).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_lifecycle_v1 import (  # noqa: E402
    HEDGE_FILLED,
    HEDGE_PENDING_TRIGGER,
    TP_ACTIVE,
    TP_FILLED,
)
from research_charts.hlm_hedge_overlay_exclusivity_v1 import sim_hline_suppressed_for_canonical_real  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import real_chart_assign  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare, validate_preview_doc  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, save_preview  # noqa: E402
from research_charts.hlm_trading_box_v2_authority_v1 import build_trading_box_v2_authoritative  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}

def _tg37_inactive_doc(live_setup_id: str) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": live_setup_id,
        "real_session_active": False,
        "pending_entry_session_active": False,
        "trade_generation": 37,
        "hedge_lifecycle_p1hfg": {"hedge_state": None, "tp_state": None},
    }


@pytest.fixture
def tg38_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr("research_charts.hlm_live_service_v1.preview_root", lambda: preview)
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path / "real_exec_empty"))
    (tmp_path / "real_exec_empty").mkdir(parents=True, exist_ok=True)
    session_holder: dict = {}

    def _load_sess(preview, symbol):
        sid = str((preview or {}).get("live_setup_id") or "")
        return dict(session_holder.get(sid) or {})

    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1._load_real_session_doc_for_preview",
        _load_sess,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda sym, sid, root=None: dict(session_holder.get(sid) or {}),
    )

    def _bind_inactive_tg37(live_setup_id: str) -> None:
        session_holder[live_setup_id] = _tg37_inactive_doc(live_setup_id)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    monkeypatch.setattr(
        "research_charts.hlm_live_p6_real_gate_v1.real_execution_armed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    ws = reset_workspace_for_tests()
    (ud / "hlm_symbol_setups.json").write_text('{"DOGEUSDT": "hlm-dogeusdt"}\n', encoding="utf-8")
    prep = live_prepare(ws, {"symbol": _SYM, "planned_long_qty": "500"})
    sid = str(prep["preview"]["live_setup_id"])
    return {
        "ws": ws,
        "preview": preview,
        "sid": sid,
        "bind_inactive_tg37": lambda: _bind_inactive_tg37(sid),
    }


def _make_hline(ws, price: str, hedge_action: str, *, direction: str = "down") -> str:
    d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=hedge_action,
        trigger_direction=direction,
        drawing_lane="live",
    )
    ws.persist_drawings()
    return d.drawing_id


def _assign(ws, preview_root, sid: str, drawing_id: str, hedge_action: str, *, direction: str = "down") -> dict:
    return real_chart_assign(
        ws,
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "drawing_id": drawing_id,
            "hedge_action": hedge_action,
            "trigger_direction": direction,
        },
        preview_root=preview_root,
    )


def test_inactive_tg37_session_does_not_suppress_pre_start_strategy_hlines(tg38_env) -> None:
    sess = _tg37_inactive_doc(tg38_env["sid"])
    meta = {"hedge_action": "hedge_open_50", "owner": "HLM_SIM"}
    assert not sim_hline_suppressed_for_canonical_real(sess, {}, "d-open", meta)
    meta_tp = {"hedge_action": "hedge_close_25", "owner": "HLM_SIM"}
    assert not sim_hline_suppressed_for_canonical_real(sess, {}, "d-tp", meta_tp)


def test_sequential_chart_assign_persists_all_strategy_lines(tg38_env) -> None:
    ws = tg38_env["ws"]
    root = tg38_env["preview"]
    sid = tg38_env["sid"]
    tg38_env["bind_inactive_tg37"]()
    sess = _tg37_inactive_doc(sid)
    spec = [
        ("hedge_open_50", "0.04771", "down"),
        ("hedge_close_25", "0.04755", "down"),
        ("re_hedge_50", "0.04733", "down"),
        ("initial_long_tp", "0.04803", "up"),
    ]
    dids: dict[str, str] = {}
    for action, px, direction in spec:
        dids[action] = _make_hline(ws, px, action, direction=direction)
        out = _assign(ws, root, sid, dids[action], action, direction=direction)
        assert out.get("ok") is True
        after = load_preview(_SYM, sid, root=root)
        if action != "initial_long_tp":
            assert action in {str(r.get("hedge_action")) for r in after.get("action_lines") or []}, action
        elif after.get("strategy", {}).get("initial_long_tp_price") in (None, ""):
            pytest.fail("initial_long_tp not reflected in preview strategy")
    prev = load_preview(_SYM, sid, root=root)
    actions = {str(r.get("hedge_action")) for r in prev.get("action_lines") or []}
    assert actions >= {"hedge_open_50", "hedge_close_25", "re_hedge_50"}
    assert len(prev.get("action_lines") or []) >= 3
    box = build_trading_box_v2_authoritative(prev, session_doc=sess)
    for action in ("hedge_open_50", "hedge_close_25", "re_hedge_50"):
        card = box["cards"][action]
        assert card.get("trigger_price"), action
        qty = card.get("qty") if card.get("qty") not in (None, "") else card.get("remaining_qty")
        assert qty not in (None, "", "0"), action


def test_drag_initial_tp_and_strategy_lines_preserve_siblings(tg38_env) -> None:
    ws = tg38_env["ws"]
    root = tg38_env["preview"]
    test_sequential_chart_assign_persists_all_strategy_lines(tg38_env)
    sid = tg38_env["sid"]
    prev = load_preview(_SYM, sid, root=root)
    fp_before = {
        (str(r.get("hedge_action")), str(r.get("sim_drawing_id")), str(r.get("trigger_price_exchange")))
        for r in prev.get("action_lines") or []
    }
    itp_did = _make_hline(ws, "0.04807", "initial_long_tp", direction="up")
    itp_out = live_drag(
        ws,
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "sim_drawing_id": itp_did,
            "trigger_price": "0.04807",
            "revision": int(prev.get("revision") or 0),
        },
    )
    assert itp_out.get("ok") is True
    sid = tg38_env["sid"]
    prev = load_preview(_SYM, sid, root=root)
    open_line = next(r for r in prev.get("action_lines") or [] if r.get("hedge_action") == "hedge_open_50")
    drag_open = live_drag(
        ws,
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "sim_drawing_id": open_line["sim_drawing_id"],
            "trigger_price": "0.04772",
            "revision": int(prev.get("revision") or 0),
        },
    )
    assert drag_open.get("ok") is True
    sid = tg38_env["sid"]
    prev = load_preview(_SYM, sid, root=root)
    fp_after = {
        (str(r.get("hedge_action")), str(r.get("sim_drawing_id")), str(r.get("trigger_price_exchange")))
        for r in prev.get("action_lines") or []
    }
    for action in ("hedge_close_25", "re_hedge_50"):
        before = [t for t in fp_before if t[0] == action]
        after = [t for t in fp_after if t[0] == action]
        assert before == after


def test_complete_setup_ready_for_start_incomplete_blocked(tg38_env) -> None:
    ws = tg38_env["ws"]
    root = tg38_env["preview"]
    test_sequential_chart_assign_persists_all_strategy_lines(tg38_env)
    sid = tg38_env["sid"]
    prev = load_preview(_SYM, sid, root=root)
    prev["sync_state"] = {"status": "SYNCED", "reasons": []}
    prev["exchange_blockers"] = []
    prev["policy_blockers"] = []
    prev["real_arm_blockers"] = []
    val = validate_preview_doc(prev, symbol=_SYM)
    assert val["hedge_valid"] is True
    assert val["ready_for_start"] is True

    broken = dict(prev)
    broken["action_lines"] = [r for r in prev.get("action_lines") or [] if r.get("hedge_action") == "re_hedge_50"]
    val2 = validate_preview_doc(broken, symbol=_SYM)
    assert val2["hedge_valid"] is False
    assert val2["ready_for_start"] is False


def test_lifecycle_collection_suppresses_only_filled_legs() -> None:
    pending_entry = {
        **_tg37_inactive_doc("sid"),
        "pending_entry_session_active": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": None, "tp_state": None},
    }
    meta_ho = {"hedge_action": "hedge_open_50"}
    assert not sim_hline_suppressed_for_canonical_real(pending_entry, {}, "d1", meta_ho)

    after_long_before_hedge = {
        **_tg37_inactive_doc("sid"),
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": None, "tp_state": None},
    }
    assert not sim_hline_suppressed_for_canonical_real(after_long_before_hedge, {}, "d1", meta_ho)

    after_hedge_fill = {
        **_tg37_inactive_doc("sid"),
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "tp_state": None},
    }
    assert sim_hline_suppressed_for_canonical_real(after_hedge_fill, {}, "d1", meta_ho)

    after_hedge_active_tp_draft = {
        **_tg37_inactive_doc("sid"),
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_PENDING_TRIGGER, "tp_state": None},
    }
    meta_tp = {"hedge_action": "hedge_close_25"}
    assert not sim_hline_suppressed_for_canonical_real(after_hedge_active_tp_draft, {}, "d-tp", meta_tp)

    after_tp_fill = {
        **_tg37_inactive_doc("sid"),
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "tp_state": TP_FILLED},
    }
    preview_tp = {
        "symbol": _SYM,
        "action_lines": [
            {
                "live_line_ref": "ll-tp",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04755",
            }
        ],
    }
    assert not sim_hline_suppressed_for_canonical_real(after_tp_fill, preview_tp, "d-tp", meta_tp)
    bound_sess = {
        **after_tp_fill,
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "order_id": "tp-oid-filled",
                "drawing_id": "d-tp",
                "confirmed_trigger_price": "0.04755",
            }
        },
    }
    assert sim_hline_suppressed_for_canonical_real(bound_sess, preview_tp, "d-tp", meta_tp)
    assert not sim_hline_suppressed_for_canonical_real(
        {**bound_sess, "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "tp_state": TP_ACTIVE}},
        preview_tp,
        "d-tp2",
        meta_tp,
    )


def test_outstanding_worker_older_revision_blind_save_clobbers_chart(tg38_env) -> None:
    """167a86cc: worker path save_preview has no merge — documents TG36 R1 outstanding defect."""
    root = tg38_env["preview"]
    sid = tg38_env["sid"]
    on_disk = {
        "symbol": _SYM,
        "live_setup_id": sid,
        "preview_id": "hlm-prev-tg38",
        "revision": 9,
        "action_lines": [
            {"live_line_ref": "ll-a", "hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04771"},
            {"live_line_ref": "ll-b", "hedge_action": "hedge_close_25", "trigger_price_exchange": "0.04755"},
        ],
        "order_plan": [{"action": "hedge_open_50", "trigger_price_exchange": "0.04771"}],
        "chart_line_unified": {"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04771"},
    }
    save_preview(on_disk, root=root)
    stale_worker = {
        **on_disk,
        "revision": 7,
        "action_lines": [],
        "order_plan": [],
        "chart_line_unified": None,
        "strategy": {"worker_tick": True},
        "readiness": {"data_source": "BYBIT_READONLY", "variant": "A"},
    }
    save_preview(stale_worker, root=root)
    loaded = load_preview(_SYM, sid, root=root)
    assert int(loaded["revision"]) == 7
    assert len(loaded.get("action_lines") or []) == 0
    assert loaded["strategy"]["worker_tick"] is True
    assert loaded["readiness"]["variant"] == "A"


def test_outstanding_worker_equal_revision_blind_save_wipes_action_lines(tg38_env) -> None:
    """167a86cc: equal-revision stale worker snapshot overwrites operator chart lines (outstanding)."""
    root = tg38_env["preview"]
    sid = tg38_env["sid"]
    on_disk = {
        "symbol": _SYM,
        "live_setup_id": sid,
        "preview_id": "hlm-prev-tg38",
        "revision": 5,
        "action_lines": [
            {"live_line_ref": "ll-a", "hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04771"},
            {"live_line_ref": "ll-b", "hedge_action": "hedge_close_25", "trigger_price_exchange": "0.04755"},
        ],
    }
    save_preview(on_disk, root=root)
    stale_worker = {
        **on_disk,
        "action_lines": [],
        "order_plan": [],
        "strategy": {"worker_tick": True},
    }
    save_preview(stale_worker, root=root)
    loaded = load_preview(_SYM, sid, root=root)
    assert int(loaded["revision"]) == 5
    assert len(loaded.get("action_lines") or []) == 0
    assert loaded["strategy"]["worker_tick"] is True