"""Typed on-disk accounting ledger document (worker-fill compatible)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ACCOUNTING_LEDGER_SCHEMA_V1 = "hlm_accounting_ledger_v1"


@dataclass
class AccountingLedgerDocument:
    """Single atomic artifact: fills + durable exec ids + scope (no competing ledger)."""

    schema: str = ACCOUNTING_LEDGER_SCHEMA_V1
    symbol: str = ""
    hedge_setup_id: str = ""
    live_setup_id: str = ""
    trade_generation: int | str | None = None
    account_scope: str = "default"
    persist_revision: int = 0
    ledger_revision: str = ""
    fills: list[dict[str, Any]] = field(default_factory=list)
    seen_execution_ids: list[str] = field(default_factory=list)
    execution_accounting_pending: dict[str, bool] = field(default_factory=dict)
    write_complete: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "symbol": self.symbol,
            "setup_id": self.hedge_setup_id,
            "hedge_setup_id": self.hedge_setup_id,
            "live_setup_id": self.live_setup_id,
            "trade_generation": self.trade_generation,
            "account_scope": self.account_scope,
            "persist_revision": self.persist_revision,
            "ledger_revision": self.ledger_revision,
            "fills": list(self.fills),
            "seen_execution_ids": sorted(set(str(x) for x in self.seen_execution_ids if str(x).strip())),
            "execution_accounting_pending": dict(self.execution_accounting_pending),
            "write_complete": self.write_complete,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AccountingLedgerDocument | None:
        if not raw:
            return None
        fills = raw.get("fills")
        if fills is not None and not isinstance(fills, list):
            return None
        pending = raw.get("execution_accounting_pending") or {}
        if not isinstance(pending, dict):
            pending = {}
        seen = raw.get("seen_execution_ids") or []
        if not isinstance(seen, list):
            seen = []
        return cls(
            schema=str(raw.get("schema") or ACCOUNTING_LEDGER_SCHEMA_V1),
            symbol=str(raw.get("symbol") or ""),
            hedge_setup_id=str(raw.get("hedge_setup_id") or raw.get("setup_id") or ""),
            live_setup_id=str(raw.get("live_setup_id") or ""),
            trade_generation=raw.get("trade_generation"),
            account_scope=str(raw.get("account_scope") or "default"),
            persist_revision=int(raw.get("persist_revision") or 0),
            ledger_revision=str(raw.get("ledger_revision") or ""),
            fills=[dict(x) for x in fills if isinstance(x, dict)] if fills else [],
            seen_execution_ids=[str(x) for x in seen],
            execution_accounting_pending={str(k): bool(v) for k, v in pending.items()},
            write_complete=bool(raw.get("write_complete", True)),
        )