"""JSON structured log formatting."""

from __future__ import annotations

import json
import logging
from typing import Any

from .redaction import redact_mapping


class StructuredJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any]
        if isinstance(record.msg, dict):
            payload = redact_mapping(dict(record.msg))
        else:
            structured = getattr(record, "hlm_structured", None)
            if isinstance(structured, dict):
                payload = redact_mapping(structured)
            else:
                payload = {"message": record.getMessage()}
        payload.setdefault("level", record.levelname)
        payload.setdefault("logger", record.name)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)