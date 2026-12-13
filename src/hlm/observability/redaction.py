"""Secret and credential redaction for structured log payloads."""

from __future__ import annotations

import re
from typing import Any

_REDACT_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "api-key",
        "secret",
        "sign",
        "signature",
        "x-bapi-sign",
        "x-bapi-api-key",
        "authorization",
        "token",
        "password",
        "passphrase",
    }
)

_BEARER = re.compile(r"Bearer\s+\S+", re.IGNORECASE)


def _redact_value(key: str, value: Any) -> Any:
    if isinstance(value, dict):
        return redact_mapping(value)
    if isinstance(value, list):
        return [redact_mapping(x) if isinstance(x, dict) else x for x in value]
    lk = key.lower().replace("-", "_")
    if lk in _REDACT_KEYS or "secret" in lk or "password" in lk:
        return "[REDACTED]"
    if isinstance(value, str) and lk == "authorization":
        return _BEARER.sub("Bearer [REDACTED]", value)
    return value


def redact_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in payload.items():
        out[k] = _redact_value(k, v)
    return out