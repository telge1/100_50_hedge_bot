"""HLM_SIM_ENABLED API gate (fail-closed)."""

from __future__ import annotations

from fastapi.responses import JSONResponse

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_hedge_schema_v1 import HlmHedgeValidationError


def sim_disabled_response() -> JSONResponse:
    return JSONResponse(
        {
            "ok": False,
            "error": "hlm_sim_disabled",
            "message": "HLM simulator requires HLM_SIM_ENABLED=1 or HLM_DEV_MODE=1",
        },
        status_code=403,
    )


def require_sim_mode() -> None:
    if not hlm_dev.sim_mode_enabled():
        raise HlmHedgeValidationError("HLM simulator not enabled")