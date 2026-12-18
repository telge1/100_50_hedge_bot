"""Restart recovery: replay fills + durable dedupe + REST gate."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from hlm.accounting import AccountingFill, AccountingState, apply_fill, replay_ledger
from hlm.observability import ComponentId, log_decision

from .document import AccountingLedgerDocument
from .durable_dedupe import DurableExecutionIdStore
from .fill_codec import fills_from_document_rows
from .rest_gate import RecoveredPositionRestEvidence, validate_recovered_accounting_against_rest
from .scope import AccountingPersistenceScope
from .store import IsolatedAccountingPersistencePort


@dataclass(frozen=True, slots=True)
class AccountingRecoveryResult:
    ok: bool
    state: AccountingState | None
    fills: tuple[AccountingFill, ...]
    dedupe: DurableExecutionIdStore
    document: AccountingLedgerDocument | None
    blockers: tuple[str, ...] = ()
    skipped_duplicate_apply: int = 0


def recover_accounting_from_port(
    port: IsolatedAccountingPersistencePort,
    scope: AccountingPersistenceScope,
    *,
    rest_evidence: RecoveredPositionRestEvidence | None = None,
) -> AccountingRecoveryResult:
    path = port.ledger_path(scope)
    from .atomic_io import interrupted_tmp_present

    if interrupted_tmp_present(path) and not path.is_file():
        return AccountingRecoveryResult(
            ok=False,
            state=None,
            fills=(),
            dedupe=DurableExecutionIdStore(),
            document=None,
            blockers=("interrupted_write_no_committed_ledger",),
        )

    doc = port.load_raw(scope)
    if doc is None:
        empty = replay_ledger([], hedge_setup_id=scope.hedge_setup_id, symbol=scope.normalized_symbol(), data_source="WORKER")
        return AccountingRecoveryResult(
            ok=True,
            state=empty,
            fills=(),
            dedupe=DurableExecutionIdStore(),
            document=None,
            blockers=(),
        )

    if doc.schema != "hlm_accounting_ledger_v1":
        return AccountingRecoveryResult(
            ok=False,
            state=None,
            fills=(),
            dedupe=DurableExecutionIdStore(),
            document=doc,
            blockers=("unknown_ledger_schema",),
        )

    if str(doc.trade_generation) != str(scope.trade_generation):
        return AccountingRecoveryResult(
            ok=False,
            state=None,
            fills=(),
            dedupe=DurableExecutionIdStore.from_ids(doc.seen_execution_ids),
            document=doc,
            blockers=("stale_trade_generation_ledger",),
        )

    fills = fills_from_document_rows(doc.fills, hedge_setup_id=scope.hedge_setup_id, symbol=scope.normalized_symbol())
    if len(fills) != len(doc.fills):
        return AccountingRecoveryResult(
            ok=False,
            state=None,
            fills=(),
            dedupe=DurableExecutionIdStore.from_ids(doc.seen_execution_ids),
            document=doc,
            blockers=("corrupt_fill_rows",),
        )

    dedupe = DurableExecutionIdStore.from_ids(doc.seen_execution_ids)
    dedupe.sync_from_fills([f.execution_id for f in fills])

    state = replay_ledger(
        fills,
        hedge_setup_id=scope.hedge_setup_id,
        symbol=scope.normalized_symbol(),
        data_source="WORKER",
    )

    if doc.ledger_revision and state.ledger_revision != doc.ledger_revision:
        return AccountingRecoveryResult(
            ok=False,
            state=state,
            fills=tuple(fills),
            dedupe=dedupe,
            document=doc,
            blockers=("ledger_revision_mismatch",),
        )

    pending = [k for k, v in doc.execution_accounting_pending.items() if v]
    for key in pending:
        if not any(key in (f.order_link_id or "", f.order_id or "") for f in fills):
            pass  # gate flag only — do not invent fills

    rest_ok, rest_blockers = validate_recovered_accounting_against_rest(scope.trade_generation, state, rest_evidence)
    blockers = list(rest_blockers)
    for key in pending:
        blockers.append(f"execution_accounting_pending:{key}")

    ok = not blockers
    if rest_evidence is not None:
        ok = ok and rest_ok

    log_decision(
        ComponentId.PERSISTENCE,
        event_name="accounting_recovery_from_port",
        message="Accounting restart recovery evaluated",
        decision="complete" if ok else "incomplete",
        inputs={"fill_count": len(fills), "dedupe_count": len(dedupe.to_sorted_list())},
        result={"blockers": blockers},
    )
    return AccountingRecoveryResult(
        ok=ok,
        state=state,
        fills=tuple(fills),
        dedupe=dedupe,
        document=doc,
        blockers=tuple(blockers),
    )


def apply_fill_durable(
    state: AccountingState,
    fill: AccountingFill,
    dedupe: DurableExecutionIdStore,
    *,
    replay_seen: set[str] | None = None,
) -> tuple[bool, bool]:
    """Return (applied_to_state, newly_marked_durable)."""
    eid = str(fill.execution_id or "").strip()
    if dedupe.seen(eid):
        log_decision(
            ComponentId.ACCOUNTING,
            event_name="apply_fill_durable",
            message="durable fill apply skipped (execution id already durable)",
            decision="duplicate",
            inputs={"execution_id": eid},
        )
        return False, False
    seen = replay_seen if replay_seen is not None else set(dedupe.to_sorted_list())
    applied = apply_fill(state, fill, seen=seen)
    if applied:
        dedupe.mark(eid)
    log_decision(
        ComponentId.ACCOUNTING,
        event_name="apply_fill_durable",
        message="durable fill apply at persistence boundary",
        decision="applied" if applied else "skipped",
        inputs={"execution_id": eid},
        result={"marked_durable": applied},
    )
    return applied, applied