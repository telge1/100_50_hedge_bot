"""Wire REAL session persistence runtime ports (dashboard legacy hooks)."""

from __future__ import annotations

from hlm.persistence.real_session_runtime_ports import install_real_session_runtime_ports


def _wire_persistence_runtime_ports() -> None:
    from .hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write
    from .hlm_direction_config_v1 import enrich_session_direction_metadata
    from .hlm_execution_trace_v1 import trace_session_persist
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    install_real_session_runtime_ports(
        assert_hlm_state_write_allowed=assert_hlm_state_write_allowed,
        enrich_session_direction_metadata=enrich_session_direction_metadata,
        trace_session_persist=trace_session_persist,
        apply_central_state_snapshot_dual_write=apply_central_state_snapshot_dual_write,
    )


__all__ = ["_wire_persistence_runtime_ports"]