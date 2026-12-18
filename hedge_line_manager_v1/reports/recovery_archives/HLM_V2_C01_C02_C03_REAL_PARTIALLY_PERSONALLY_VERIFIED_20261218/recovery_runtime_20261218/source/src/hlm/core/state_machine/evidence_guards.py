"""V2 evidence gates — defer lifecycle confirmation without replacing legacy derive body."""

from __future__ import annotations

from hlm.positions.constants import CONFLICTING, READ_FAILED, STALE

from .constants import S0_IDLE, S1_PREPARED, S10_COMPLETED
from .inputs import StateDerivationRequest

_SETUP_ONLY = frozenset({S0_IDLE, S1_PREPARED})


def collect_evidence_blockers(request: StateDerivationRequest) -> tuple[str, ...]:
    blockers: list[str] = []
    sess_tg = request.session.trade_generation()
    if request.reconciliation is not None:
        if not request.reconciliation.rest_complete:
            blockers.append("reconciliation_rest_incomplete")
        blockers.extend(f"reconciliation:{b}" for b in request.reconciliation.blockers if b)
        rtg = request.reconciliation.trade_generation
        if rtg is not None and sess_tg is not None and str(rtg) != str(sess_tg):
            blockers.append("reconciliation_stale_trade_generation")
    if request.position_authority is not None:
        fresh = str(request.position_authority.freshness or request.position_authority.bundle.get("freshness") or "")
        if fresh in (STALE, CONFLICTING, READ_FAILED):
            blockers.append(f"position_authority_{fresh.lower()}")
        ptg = request.position_authority.trade_generation or request.position_authority.bundle.get("trade_generation")
        if ptg is not None and sess_tg is not None and str(ptg) != str(sess_tg):
            blockers.append("position_authority_stale_trade_generation")
    if request.accounting is not None:
        if not request.accounting.recovery_ok:
            blockers.append("accounting_recovery_incomplete")
        blockers.extend(f"accounting_recovery:{b}" for b in request.accounting.recovery_blockers if b)
    return tuple(sorted(set(blockers)))


def lifecycle_confirmation_eligible(*, main_state: str, evidence_blockers: tuple[str, ...]) -> bool:
    if not evidence_blockers:
        return True
    if main_state in _SETUP_ONLY:
        return True
    return False