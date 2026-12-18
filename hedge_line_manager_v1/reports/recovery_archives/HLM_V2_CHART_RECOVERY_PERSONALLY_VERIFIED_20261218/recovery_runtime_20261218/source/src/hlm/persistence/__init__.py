"""Accounting ledger I/O and REAL LIVE session persistence."""

from .document import ACCOUNTING_LEDGER_SCHEMA_V1, AccountingLedgerDocument
from .durable_dedupe import DurableExecutionIdStore
from .recovery import AccountingRecoveryResult, apply_fill_durable, recover_accounting_from_port
from .rest_gate import RecoveredPositionRestEvidence, validate_recovered_accounting_against_rest
from .scope import AccountingPersistenceScope
from .session_patch import SESSION_PATCH_UNSET, merge_session_doc_patch
from .session_revision import HlmSessionRevisionStaleError, RealSessionPersistError
from .store import IsolatedAccountingPersistencePort
from .real_session_store import (
    DATA_SOURCE,
    load_real_session,
    mutate_real_session,
    persist_real_session_patch,
    resolve_real_exec_dir,
    save_real_session,
    session_path,
)

__all__ = [
    "ACCOUNTING_LEDGER_SCHEMA_V1",
    "AccountingLedgerDocument",
    "AccountingPersistenceScope",
    "AccountingRecoveryResult",
    "DATA_SOURCE",
    "DurableExecutionIdStore",
    "HlmSessionRevisionStaleError",
    "IsolatedAccountingPersistencePort",
    "RealSessionPersistError",
    "RecoveredPositionRestEvidence",
    "SESSION_PATCH_UNSET",
    "apply_fill_durable",
    "load_real_session",
    "merge_session_doc_patch",
    "mutate_real_session",
    "persist_real_session_patch",
    "recover_accounting_from_port",
    "resolve_real_exec_dir",
    "save_real_session",
    "session_path",
    "validate_recovered_accounting_against_rest",
]