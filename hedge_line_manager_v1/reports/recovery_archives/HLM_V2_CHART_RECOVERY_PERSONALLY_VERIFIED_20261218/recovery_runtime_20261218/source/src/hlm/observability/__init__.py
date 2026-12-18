"""Central observability and component logging (Phase 1c foundation)."""

from .bootstrap import configure_observability, is_configured, shutdown_observability
from .components import ComponentId
from .config import ObservabilityConfig, default_log_root, load_observability_config
from .context import bind_observability_context, get_observability_context, observability_context_scope
from .execution_trace import EXECUTION_TRACE_ENV_DIR, EXECUTION_TRACE_ENV_MODE
from .models import ObservabilityContext, StructuredLogEvent, utc_now_iso
from .queue_stats import dropped_event_count, record_dropped_events, reset_dropped_event_count
from .routing import emit_structured_event, get_component_logger, log_decision, logger_name
from .redaction import redact_mapping

__all__ = [
    "ComponentId",
    "EXECUTION_TRACE_ENV_DIR",
    "EXECUTION_TRACE_ENV_MODE",
    "ObservabilityConfig",
    "ObservabilityContext",
    "StructuredLogEvent",
    "bind_observability_context",
    "configure_observability",
    "default_log_root",
    "dropped_event_count",
    "emit_structured_event",
    "get_component_logger",
    "get_observability_context",
    "is_configured",
    "load_observability_config",
    "log_decision",
    "logger_name",
    "observability_context_scope",
    "record_dropped_events",
    "redact_mapping",
    "reset_dropped_event_count",
    "shutdown_observability",
    "utc_now_iso",
]