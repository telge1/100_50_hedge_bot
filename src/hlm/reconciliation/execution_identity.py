"""Execution identity registry for duplicate detection (in-process, not a ledger)."""

from __future__ import annotations

from dataclasses import dataclass, field

from hlm.exchange.bybit.rest.models import ExecutionSnapshot

from .contracts import ExecutionCorrelationKey, LegRoleBinding, ReconciliationScope
from .evidence_models import ExecutionReconciliationEvidence


@dataclass
class ExecutionIdentityRegistry:
    """Tracks seen exec ids per scope — parity with worker dedup intent."""

    _seen: dict[str, ExecutionCorrelationKey] = field(default_factory=dict)

    def clear(self) -> None:
        self._seen.clear()

    def _scoped_id(self, scope: ReconciliationScope, exec_id: str) -> str:
        gen = scope.trade_generation if scope.trade_generation is not None else "0"
        return f"{scope.account_scope}:{scope.normalized_symbol()}:{scope.live_setup_id}:{gen}:{exec_id}"

    def register(self, scope: ReconciliationScope, key: ExecutionCorrelationKey) -> tuple[bool, bool]:
        """Return (duplicate_of_prior, conflicting_identity)."""
        eid = key.normalized_exec_id()
        if not eid:
            return False, False
        slot = self._scoped_id(scope, eid)
        prior = self._seen.get(slot)
        if prior is None:
            self._seen[slot] = key
            return False, False
        conflict = (prior.order_id or "") != (key.order_id or "") or (prior.order_link_id or "") != (
            key.order_link_id or ""
        )
        return True, conflict

    def evaluate_execution(
        self,
        scope: ReconciliationScope,
        row: ExecutionSnapshot,
        *,
        leg_role: LegRoleBinding | None,
    ) -> ExecutionReconciliationEvidence:
        key = ExecutionCorrelationKey(
            exec_id=row.execution_id,
            order_id=row.order_id or None,
            order_link_id=row.order_link_id or None,
            position_idx=row.position_idx,
        )
        dup, conflict = self.register(scope, key)
        qty = str(row.exec_qty) if row.exec_qty is not None else None
        price = str(row.exec_price) if row.exec_price is not None else None
        fee = str(row.exec_fee) if row.exec_fee is not None else None
        fee_ccy = str(row.fee_currency) if row.fee_currency else None
        exec_ts = str(row.exec_time_ms) if row.exec_time_ms is not None else None
        reason = None
        if conflict:
            reason = "execution_identity_conflict"
        elif dup:
            reason = "duplicate_execution_id"
        return ExecutionReconciliationEvidence(
            scope=scope,
            key=key,
            leg_role=leg_role,
            known_identity=bool(key.normalized_exec_id()),
            duplicate_of_prior=dup,
            conflicting_identity=conflict,
            exec_qty=qty,
            exec_price=price,
            order_status_hint=row.order_status,
            exec_fee=fee,
            fee_currency=fee_ccy,
            exec_time_ms=exec_ts,
            reason=reason,
        )