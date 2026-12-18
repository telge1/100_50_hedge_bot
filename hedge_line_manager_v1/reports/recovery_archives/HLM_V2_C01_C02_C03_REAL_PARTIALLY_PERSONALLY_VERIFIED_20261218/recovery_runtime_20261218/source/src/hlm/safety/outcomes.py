"""Post-outcome authorization semantics — no automatic duplicate submission."""

from __future__ import annotations

from .rejection_codes import AUTH_AMBIGUOUS_BLOCKS_RESUBMIT

_ACK_ACCEPTED = "ack_accepted"
_ACK_AMBIGUOUS = "ack_ambiguous"
_EXCHANGE_REJECTED = "exchange_rejected"


def may_authorize_fresh_submission_after_outcome(phase: str, *, exchange_acknowledged: bool) -> bool:
    """Only a clear exchange acknowledgement authorizes a dependent follow-up on the same intent."""
    return phase == _ACK_ACCEPTED and exchange_acknowledged


def resubmit_rejection_for_prior_outcome(phase: str, *, exchange_acknowledged: bool) -> str | None:
    if phase == _ACK_AMBIGUOUS:
        return AUTH_AMBIGUOUS_BLOCKS_RESUBMIT
    if phase == _EXCHANGE_REJECTED:
        return None
    if not may_authorize_fresh_submission_after_outcome(phase, exchange_acknowledged=exchange_acknowledged):
        return AUTH_AMBIGUOUS_BLOCKS_RESUBMIT
    return None