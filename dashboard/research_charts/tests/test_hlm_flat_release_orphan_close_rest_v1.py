"""Flat release archives orphan close_rest_auto_v1 so second REAL START is not blocked (139c6245)."""

from __future__ import annotations

from hlm.reconciliation.flat_position_lifecycle import (
    FLAT_RECONCILE_STATUS,
    _archive_obsolete_preview_lines_after_confirmed_flat,
)


def test_orphan_close_rest_archived_after_confirmed_flat_release() -> None:
    session = {
        "symbol": "DOGEUSDT",
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "real_session_active": False,
        "pending_entry_session_active": False,
    }
    preview = {
        "symbol": "DOGEUSDT",
        "real_session_active": False,
        "pending_entry_session_active": False,
        "revision": 2,
        "action_lines": [
            {
                "live_line_ref": "close_rest_auto_v1",
                "hedge_action": "hedge_close_rest",
                "trigger_direction": "up",
            },
            {
                "live_line_ref": "L-hedge",
                "hedge_action": "hedge_open_50",
                "sim_drawing_id": "d-keep",
            },
        ],
        "archived_action_lines": [],
    }
    _archive_obsolete_preview_lines_after_confirmed_flat(preview, session)
    refs = [str(l.get("live_line_ref") or "") for l in preview.get("action_lines") or []]
    assert "close_rest_auto_v1" not in refs
    assert any(
        str(a.get("pre_start_archive_reason") or "")
        in ("post_trade_close_rest_retired", "orphan_automatic_close_rest_no_chart_binding")
        for a in preview.get("archived_action_lines") or []
    )
    assert int(preview.get("revision") or 0) == 3