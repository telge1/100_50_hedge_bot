"""Coordinator write gate — ``stage_pending=False`` and unresolved REAL safety.

``require_coordinator_write_authorization`` always evaluates the trade coordinator when
enforcement is on. ``stage_pending=False`` skips ``stage_pending_intent_for_write`` only;
authorization still requires an allowed coordinator action row and issues ``action_id``.

**Unresolved REAL safety:** call sites below use ``stage_pending=False``. Coordinator
pending-intent durability is **not** staged; each path must prove its own idempotency
before exchange egress. Treat as open until individually verified and documented.

Known ``stage_pending=False`` call sites (coordinator action still required):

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

UNRESOLVED_REAL_SAFETY_STAGE_PENDING_FALSE: tuple[str, ...] = STAGE_PENDING_FALSE_CALL_SITES

__all__ = [
    "STAGE_PENDING_FALSE_CALL_SITES",
    "UNRESOLVED_REAL_SAFETY_STAGE_PENDING_FALSE",
]