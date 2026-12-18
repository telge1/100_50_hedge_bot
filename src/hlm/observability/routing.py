"""Component logger registry and structured emit helpers."""

from __future__ import annotations

import logging
from typing import Any, Mapping

from .components import ComponentId
from .context import get_observability_context
from .models import StructuredLogEvent
from .redaction import redact_mapping

_LOG_PREFIX = "hlm.obs"


def logger_name(component: ComponentId) -> str:
    return f"{_LOG_PREFIX}.{component.value}"


def get_component_logger(component: ComponentId) -> logging.Logger:
    return logging.getLogger(logger_name(component))


def emit_structured_event(event: StructuredLogEvent) -> None:
    """Emit without mutating trading state; failures must not raise to callers."""
    from dataclasses import asdict

    logger = get_component_logger(event.component)
    payload = event.to_dict()
    ctx_block = dict(payload.get("context") or {})
    for k, v in asdict(get_observability_context()).items():
        if v is not None:
            ctx_block.setdefault(k, v)
    if ctx_block:
        payload["context"] = ctx_block
    if event.inputs:
        payload["inputs"] = redact_mapping(dict(event.inputs))
    if event.result:
        payload["result"] = redact_mapping(dict(event.result))
    if event.extra:
        payload["extra"] = redact_mapping(dict(event.extra))
    level = getattr(logging, event.level.upper(), logging.INFO)
    try:
        logger.log(level, event.message, extra={"hlm_structured": payload})
    except Exception:
        logging.getLogger(logger_name(ComponentId.GLOBAL_ERROR)).exception(
            "observability_emit_failed",
            extra={"hlm_structured": {"event_name": event.event_name, "component": event.component.value}},
        )


def log_decision(
    component: ComponentId,
    *,
    event_name: str,
    message: str,
    decision: str,
    rejection_reason: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    result: Mapping[str, Any] | None = None,
    duration_ms: float | None = None,
    level: str = "INFO",
) -> None:
    emit_structured_event(
        StructuredLogEvent(
            component=component,
            level=level,
            event_name=event_name,
            message=message,
            decision=decision,
            rejection_reason=rejection_reason,
            inputs=inputs,
            result=result,
            duration_ms=duration_ms,
        )
    )