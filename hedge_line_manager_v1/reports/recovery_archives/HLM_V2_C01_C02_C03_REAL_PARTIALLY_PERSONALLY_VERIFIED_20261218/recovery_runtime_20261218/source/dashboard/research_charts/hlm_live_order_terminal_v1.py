"""Order terminal resolution — legacy import path (canonical body in ``hlm.reconciliation``)."""

from __future__ import annotations

from hlm.reconciliation.constants import OPEN_STATUSES, TERMINAL_STATUSES, normalize_order_status
from hlm.reconciliation.order_terminal_polling import resolve_order_terminal

from .hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

_wire_reconciliation_runtime_ports()

_norm_status = normalize_order_status

__all__ = [
    "OPEN_STATUSES",
    "TERMINAL_STATUSES",
    "_norm_status",
    "resolve_order_terminal",
]