"""Isolated file port for accounting ledger documents (tests / harness only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from hlm.accounting import AccountingFill, replay_ledger
from hlm.observability import ComponentId, log_decision

from .atomic_io import atomic_write_json, interrupted_tmp_present, read_json
from .document import ACCOUNTING_LEDGER_SCHEMA_V1, AccountingLedgerDocument
from .durable_dedupe import DurableExecutionIdStore
from .fill_codec import fills_from_document_rows
from .scope import AccountingPersistenceScope


@dataclass
class IsolatedAccountingPersistencePort:
    """Writes under ``root`` only — does not touch production ``user_data``."""

    root: Path
    writes_enabled: bool = True
    _paths: dict[str, Path] = field(default_factory=dict)

    def ledger_path(self, scope: AccountingPersistenceScope) -> Path:
        key = scope.storage_key()
        if key not in self._paths:
            self._paths[key] = self.root / f"ledger_{key}.json"
        return self._paths[key]

    def build_document(
        self,
        scope: AccountingPersistenceScope,
        fills: list[AccountingFill],
        *,
        dedupe: DurableExecutionIdStore,
        execution_accounting_pending: dict[str, bool] | None = None,
        prior_revision: int = 0,
    ) -> AccountingLedgerDocument:
        rows = [f.to_dict() for f in fills]
        ordered = fills_from_document_rows(rows, hedge_setup_id=scope.hedge_setup_id, symbol=scope.normalized_symbol())
        state = replay_ledger(
            ordered,
            hedge_setup_id=scope.hedge_setup_id,
            symbol=scope.normalized_symbol(),
            data_source="WORKER",
        )
        return AccountingLedgerDocument(
            schema=ACCOUNTING_LEDGER_SCHEMA_V1,
            symbol=scope.normalized_symbol(),
            hedge_setup_id=scope.hedge_setup_id,
            live_setup_id=scope.live_setup_id,
            trade_generation=scope.trade_generation,
            account_scope=scope.account_scope,
            persist_revision=prior_revision + 1,
            ledger_revision=state.ledger_revision,
            fills=rows,
            seen_execution_ids=dedupe.to_sorted_list(),
            execution_accounting_pending=dict(execution_accounting_pending or {}),
            write_complete=True,
        )

    def save(
        self,
        scope: AccountingPersistenceScope,
        doc: AccountingLedgerDocument,
    ) -> bool:
        if not self.writes_enabled:
            log_decision(
                ComponentId.PERSISTENCE,
                event_name="accounting_ledger_save_skipped",
                message="isolated persistence writes disabled",
                decision="skip",
                inputs={"scope": scope.storage_key()},
            )
            return False
        path = self.ledger_path(scope)
        payload = doc.to_dict()
        payload["write_complete"] = True
        atomic_write_json(path, payload)
        log_decision(
            ComponentId.PERSISTENCE,
            event_name="accounting_ledger_saved",
            message="Atomic accounting ledger persisted",
            decision="complete",
            inputs={
                "path": str(path),
                "fill_count": len(doc.fills),
                "persist_revision": doc.persist_revision,
            },
        )
        return True

    def load_raw(self, scope: AccountingPersistenceScope) -> AccountingLedgerDocument | None:
        path = self.ledger_path(scope)
        if interrupted_tmp_present(path) and not path.is_file():
            return None
        raw = read_json(path)
        if raw is None:
            return None
        doc = AccountingLedgerDocument.from_dict(raw)
        if doc is None or not doc.write_complete:
            return None
        return doc

    def simulate_interrupted_write(self, scope: AccountingPersistenceScope, doc: AccountingLedgerDocument) -> None:
        """Test helper — leave ``.tmp`` without replacing main file."""
        path = self.ledger_path(scope)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        import json

        incomplete = doc.to_dict()
        incomplete["write_complete"] = False
        tmp.write_text(json.dumps(incomplete, indent=2), encoding="utf-8")