"""Exchange error shaping for API responses (no credential leakage)."""

from __future__ import annotations

from typing import Any


def sanitize_exchange_error(raw: Any) -> dict[str, Any] | None:
    if not raw or not isinstance(raw, dict):
        return None
    out: dict[str, Any] = {}
    if raw.get("retCode") is not None:
        out["ret_code"] = raw.get("retCode")
    if raw.get("retMsg"):
        out["ret_msg"] = str(raw.get("retMsg"))
    if raw.get("http_status") is not None:
        out["http_status"] = raw.get("http_status")
    if raw.get("exception"):
        out["exception_type"] = "transport"
        out["message"] = str(raw.get("exception"))[:200]
    elif raw.get("error") and "ret_code" not in out:
        out["message"] = str(raw.get("error"))[:200]
    return out or None


__all__ = ["sanitize_exchange_error"]