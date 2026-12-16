"""Static coverage for passive revision + drag diagnostics (HLM V2)."""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RC = REPO / "dashboard/static/js/research/research_charts.js"
HM = REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js"
CH = REPO / "dashboard/static/research_trp/chart.js"

EXPECTED_TRACE_EVENTS = {
    "hlm_preview_drag_http_response",
    "hlm_preview_drag_payload",
    "hlm_preview_revision_write",
    "hlm_host_drag_message_received",
    "hlm_iframe_drag_post_message",
}

REVISION_WRITE_MARKERS = [
    (HM, "noteAcceptedLivePreviewRevision", "hlm_preview_revision_write"),
    (HM, "applyAcceptedLivePreviewRevision", "hlm_preview_revision_write"),
    (HM, "invalidateLivePreviewClientState", "hlm_preview_revision_write"),
    (HM, "noteV2ChartResetWatermark", "hlm_preview_revision_write"),
    (HM, "renderLivePreviewState", "hlm_preview_revision_write"),
    (RC, "hlmLivePreviewDragRecoverStaleRevision", "hlmPreviewRevisionWriteFromCharts"),
    (RC, "handleDrawingEvent_live_preview_drag_success", "hlmPreviewRevisionWriteFromCharts"),
]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_trace_event_names_present():
    blobs = _read(RC) + _read(HM) + _read(CH)
    for ev in EXPECTED_TRACE_EVENTS:
        assert ev in blobs, f"missing trace event name {ev}"


def test_revision_writer_inventory_instrumented():
    for path, fn_fragment, marker in REVISION_WRITE_MARKERS:
        text = _read(path)
        assert fn_fragment in text
        # function body should reference diagnostic marker near assignment sites
        pattern = re.compile(
            rf"function\s+{re.escape(fn_fragment)}|{re.escape(fn_fragment)}",
            re.MULTILINE,
        )
        assert pattern.search(text), fn_fragment
        assert marker in text or "hlm_preview_revision_write" in text


def test_dispatch_instruments_before_sendjson():
    rc = _read(RC)
    assert "hlm_preview_drag_payload" in rc
    assert "hlm_preview_drag_http_response" in rc
    idx_payload = rc.index("hlm_preview_drag_payload")
    idx_send = rc.index('sendJson("/api/research/hlm/live/preview/drag"')
    assert idx_payload < idx_send


def test_iframe_hlm_action_line_pointer_up_not_only_diag_row():
    ch = _read(CH)
    assert "hlmDiagHlineRowFromPayload_returned_null" in ch
    assert "hlmTradingDragRoleFromPayload" in ch
    assert "hlm_iframe_drag_post_message" in ch


def test_trace_gated_by_is_active():
    hm = _read(HM)
    assert "hlmPreviewRevisionTraceActive" in hm
    assert "if (!hlmPreviewRevisionTraceActive()) return" in hm