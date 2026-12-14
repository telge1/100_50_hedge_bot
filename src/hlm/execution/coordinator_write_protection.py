"""Coordinator write gate — how ``stage_pending=False`` still protects exchange writes.

``require_coordinator_write_authorization`` always evaluates the trade coordinator when
enforcement is on. ``stage_pending=False`` skips ``stage_pending_intent_for_write`` only;
authorization still requires an allowed coordinator action row and issues ``action_id``.

Callers using ``stage_pending=False`` must enforce their own durable pending-intent /
idempotency invariant (e.g. entry already mapped, closure already staged) before calling
exchange egress. Paths known to use ``stage_pending=False``:

- ``hlm_live_real_initial_tp_authorization_v1`` (TP setup after entry confirm)
- ``hlm_live_exit_order_coordination_v1`` (coordinated exit amendments)
- ``hlm_live_full_trade_closure_v1`` (signed close-rest)
"""

from __future__ import annotations

STAGE_PENDING_FALSE_CALL_SITES: tuple[str, ...] = (
    "hlm_live_real_initial_tp_authorization_v1",
    "hlm_live_exit_order_coordination_v1",
    "hlm_live_full_trade_closure_v1",
)

__all__ = ["STAGE_PENDING_FALSE_CALL_SITES"]