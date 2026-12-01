"""HLM HTTP routes must be registered on a fresh app (stale uvicorn would miss them)."""

from __future__ import annotations

from pathlib import Path
import sys

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from fastapi import FastAPI  # noqa: E402

from research_charts.api import build_router  # noqa: E402

HLM_PATHS = {
    "/api/research/hlm/status",
    "/api/research/hlm/hedge/assign",
    "/api/research/hlm/hedge/clear",
    "/api/research/hlm/panel-state",
    "/api/research/hlm/worker/status",
    "/api/research/hlm/exchange/readiness",
    "/api/research/hlm/exchange/positions",
    "/api/research/hlm/exchange/orders",
    "/api/research/hlm/exchange/account",
    "/api/research/hlm/live/status",
    "/api/research/hlm/live/preview/prepare",
    "/api/research/hlm/live/preview",
    "/api/research/hlm/live/preview/validate",
    "/api/research/hlm/live/preview/discard",
    "/api/research/hlm/live/preview/drag",
    "/api/research/hlm/live/real/preflight",
    "/api/research/hlm/live/start",
    "/api/research/hlm/live/prepare/orders",
    "/api/research/hlm/live/mock/start",
    "/api/research/hlm/live/mock/fill",
    "/api/research/hlm/live/mock/drag-cr",
    "/api/research/hlm/live/mock/state",
    "/api/research/hlm/live/mock/exit-drag-cr",
    "/api/research/hlm/live/mock/pause",
    "/api/research/hlm/live/mock/resume",
    "/api/research/hlm/live/mock/line-add",
    "/api/research/hlm/live/mock/line-delete",
}


def _paths() -> set[str]:
    app = FastAPI()
    app.include_router(build_router(require_auth=lambda: {"u": "t"}, render_template=lambda *a, **k: ""))
    return {getattr(r, "path", None) for r in app.routes if getattr(r, "path", None)}


def test_hlm_routes_on_fresh_router():
    paths = _paths()
    for p in HLM_PATHS:
        assert p in paths, f"missing route {p}"