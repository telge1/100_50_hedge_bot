"""HLM ↔ order_engine.CentralOrderOperations (legacy import path)."""

from __future__ import annotations

from hlm.execution.canonical_order_ops_bridge import *  # noqa: F403

from .hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports

_wire_execution_runtime_ports()