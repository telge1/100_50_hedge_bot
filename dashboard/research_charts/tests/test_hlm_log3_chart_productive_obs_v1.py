"""LOG-3 productive chart observability — component log mirror and trace routing."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_execution_trace_v1 import (  # noqa: E402
    central_trace_path,
    flush_execution_trace_for_tests,
    resolve_trace_routing_live_setup_id,
    trace_api_roundtrip,
    trace_ingest_frontend_batch,
)
from research_charts.hlm_live_chart_sync_obs_v1 import (  # noqa: E402
    mirror_chart_frontend_trace_event,
    obs_chart_preview_drag_server_outcome,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402


@pytest.fixture(autouse=True)
def _drain_global_trace_queue():
    flush_execution_trace_for_tests(block_ms=1500)
    yield
    flush_execution_trace_for_tests(block_ms=1500)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(trace_dir))
    flush_execution_trace_for_tests(block_ms=1500)
    emitted: list[dict] = []

    def _capture_emit(component, **kwargs):
        emitted.append({"component": component, **kwargs})

    monkeypatch.setattr("research_charts.hlm_live_chart_sync_obs_v1._emit", _capture_emit)
    yield {"tmp": tmp_path, "trace_dir": trace_dir, "emitted": emitted}


def test_resolve_trace_routing_explicit_and_preview_id(env, monkeypatch):
    sid = "hlm-dogeusdt-abc-live"
    assert (
        resolve_trace_routing_live_setup_id(
            {"live_setup_id": sid, "symbol": "DOGEUSDT"},
            symbol="DOGEUSDT",
        )
        == sid
    )
    from research_charts.hlm_live_store_v1 import preview_path, resolve_live_preview_dir

    preview_id = "hlm-prev-log3-test"
    doc = {
        "preview_id": preview_id,
        "live_setup_id": sid,
        "symbol": "DOGEUSDT",
        "revision": 1,
        "action_lines": [],
    }
    p = preview_path("DOGEUSDT", sid, root=resolve_live_preview_dir())
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert (
        resolve_trace_routing_live_setup_id(
            {"symbol": "DOGEUSDT", "preview_id": preview_id},
            symbol="DOGEUSDT",
        )
        == sid
    )
    assert resolve_trace_routing_live_setup_id({"symbol": "DOGEUSDT"}, symbol="DOGEUSDT") is None


def test_api_roundtrip_routes_known_setup_to_per_setup_jsonl(env):
    sid = "hlm-dogeusdt-t-live"
    trace_api_roundtrip(
        endpoint="POST /api/research/hlm/live/preview/drag",
        body={"symbol": "DOGEUSDT", "live_setup_id": sid, "trace_id": "hlm-tr-log3"},
        fn=lambda: {"ok": False, "error": "hlm_live_validation", "message": "partial_tp_preview_locked"},
    )
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id=sid)
    assert path.is_file()
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(r.get("stage") == "backend_http" and r.get("live_setup_id") == sid for r in rows)
    central = env["trace_dir"] / "hlm_e2e_execution_trace.jsonl"
    if central.is_file():
        cent_rows = [json.loads(line) for line in central.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert not any(
            r.get("payload", {}).get("endpoint", "").endswith("preview/drag") for r in cent_rows if r.get("stage") == "backend_http"
        )


def test_api_roundtrip_unknown_setup_stays_central(env):
    trace_api_roundtrip(
        endpoint="POST /api/research/hlm/live/preview/drag",
        body={"symbol": "UNKNOWNX", "trace_id": "hlm-tr-unknown"},
        fn=lambda: {"ok": False},
    )
    flush_execution_trace_for_tests(block_ms=2000)
    central = env["trace_dir"] / "hlm_e2e_execution_trace.jsonl"
    assert central.is_file(), list(env["trace_dir"].glob("*.jsonl"))
    rows = [json.loads(line) for line in central.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(r.get("stage") == "backend_http" for r in rows)
    assert all(r.get("live_setup_id") in (None, "") for r in rows)


def test_frontend_mirror_allowlist_and_no_pointer_move_flood(env):
    mirror_chart_frontend_trace_event(
        event_type="hlm_pointer_drag_start",
        payload={"symbol": "DOGEUSDT"},
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
    )
    mirror_chart_frontend_trace_event(
        event_type="hlm_preview_drag_payload",
        payload={"observation_phase": "payload_construction", "trigger_price": 1.0},
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
    )
    mirror_chart_frontend_trace_event(
        event_type="hlm_pointer_drag_blocked",
        payload={"block_reason": "obsolete_sim_drawing_real_hedge_present", "drawing_id": "d-x"},
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
    )
    assert len(env["emitted"]) == 1
    row = env["emitted"][0]
    assert row["event_name"] == "chart_frontend_pointer_drag_blocked"
    assert row["inputs"]["observation_authority"] == "frontend_observed"


def test_ingest_mirrors_http_response_and_drag_release(env):
    body = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-t-live",
        "trace_id": "hlm-tr-ingest",
        "events": [
            {
                "stage": "chart",
                "event_type": "hlm_preview_drag_http_response",
                "payload": {
                    "requested_trigger_price": 0.05,
                    "requested_revision": 3,
                    "response_rejected": True,
                    "returned_authoritative_line_price": "0.049",
                },
            },
            {
                "stage": "chart",
                "event_type": "drag_release",
                "payload": {
                    "rollback": True,
                    "confirmed_price": "0.049",
                    "api_response": {"ok": False, "message": "partial_tp_preview_locked", "preview_revision": 4},
                },
            },
        ],
    }
    out = trace_ingest_frontend_batch(body)
    assert out["ok"] and out["accepted"] == 2
    flush_execution_trace_for_tests()
    names = {e["event_name"] for e in env["emitted"]}
    assert "chart_frontend_preview_drag_http" in names
    assert "chart_frontend_drag_release" in names


def test_server_outcome_accepted_rejected_blocked(env):
    obs_chart_preview_drag_server_outcome(
        body={"symbol": "DOGEUSDT", "trigger_price": "0.05", "revision": 2, "sim_drawing_id": "d-1"},
        result={
            "ok": True,
            "preview": {
                "symbol": "DOGEUSDT",
                "live_setup_id": "hlm-dogeusdt-t-live",
                "revision": 3,
            },
            "updated_line": {
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.05",
                "exchange_status": "DRAFT",
            },
            "trading_box_v2": {
                "preview_revision": 3,
                "cards": {
                    "hedge_close_25": {
                        "trigger_price": "0.05",
                        "status": "DRAFT",
                        "live_line_ref": "ll-1",
                        "remaining_qty": "125",
                    }
                },
            },
        },
        http_status=200,
    )
    obs_chart_preview_drag_server_outcome(
        body={"symbol": "DOGEUSDT", "trigger_price": "0.06", "revision": 3},
        validation_detail={
            "message": "partial_tp_preview_locked",
            "revert_price": "0.05",
            "preview_revision": 4,
            "chart_rollback": True,
        },
        http_status=400,
    )
    obs_chart_preview_drag_server_outcome(
        body={"symbol": "DOGEUSDT"},
        result={"ok": False, "error": "v2_chart_line_drag_blocked", "chart_rollback": True, "revert_price": "0.05"},
        http_status=400,
    )
    server = [e for e in env["emitted"] if e["event_name"] == "chart_preview_drag_server_outcome"]
    assert len(server) == 3
    assert server[0]["decision"] == "accepted"
    assert server[0]["inputs"]["observation_authority"] == "server_authoritative"
    assert server[0]["inputs"]["confirmed_preview_price"] == "0.05"
    assert server[0]["inputs"]["trading_box_card"]["status"] == "DRAFT"
    assert server[1]["decision"] == "rejected"
    assert server[1]["inputs"]["confirmed_preview_price"] == "0.05"
    assert server[2]["decision"] == "rollback"


def test_logging_failure_isolation_does_not_break_ingest(env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_chart_sync_obs_v1.mirror_chart_frontend_trace_event",
        MagicMock(side_effect=RuntimeError("obs down")),
    )
    out = trace_ingest_frontend_batch(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-dogeusdt-t-live",
            "events": [{"stage": "chart", "event_type": "hlm_pointer_drag_blocked", "payload": {"block_reason": "x"}}],
        }
    )
    assert out["ok"] and out["accepted"] == 1