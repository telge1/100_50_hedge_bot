"""Injectable hooks for REAL session persistence (dashboard trace, isolation, dual-write)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

REAL_SESSION_PORT_MISSING_ASSERT_WRITE = "real_session_port_missing:assert_hlm_state_write_allowed"
REAL_SESSION_PORT_MISSING_ENRICH = "real_session_port_missing:enrich_session_direction_metadata"

AssertHlmStateWriteAllowed = Callable[[Any], None]
EnrichSessionDirectionMetadata = Callable[[dict[str, Any]], None]
TraceSessionPersist = Callable[..., None]
ApplyCentralStateSnapshotDualWrite = Callable[[dict[str, Any]], Any | None]


@dataclass
class RealSessionRuntimePorts:
    assert_hlm_state_write_allowed: AssertHlmStateWriteAllowed | None = None
    enrich_session_direction_metadata: EnrichSessionDirectionMetadata | None = None
    trace_session_persist: TraceSessionPersist | None = None
    apply_central_state_snapshot_dual_write: ApplyCentralStateSnapshotDualWrite | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORTS = RealSessionRuntimePorts()


def real_session_runtime_ports() -> RealSessionRuntimePorts:
    return _PORTS


def install_real_session_runtime_ports(
    *,
    assert_hlm_state_write_allowed: AssertHlmStateWriteAllowed | None = None,
    enrich_session_direction_metadata: EnrichSessionDirectionMetadata | None = None,
    trace_session_persist: TraceSessionPersist | None = None,
    apply_central_state_snapshot_dual_write: ApplyCentralStateSnapshotDualWrite | None = None,
    **extras: Any,
) -> None:
    global _PORTS
    if assert_hlm_state_write_allowed is not None:
        _PORTS.assert_hlm_state_write_allowed = assert_hlm_state_write_allowed
    if enrich_session_direction_metadata is not None:
        _PORTS.enrich_session_direction_metadata = enrich_session_direction_metadata
    if trace_session_persist is not None:
        _PORTS.trace_session_persist = trace_session_persist
    if apply_central_state_snapshot_dual_write is not None:
        _PORTS.apply_central_state_snapshot_dual_write = apply_central_state_snapshot_dual_write
    _PORTS.extras.update(extras)


__all__ = [
    "REAL_SESSION_PORT_MISSING_ASSERT_WRITE",
    "REAL_SESSION_PORT_MISSING_ENRICH",
    "RealSessionRuntimePorts",
    "install_real_session_runtime_ports",
    "real_session_runtime_ports",
]