"""Scope keys for isolated accounting persistence (no production paths)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AccountingPersistenceScope:
    symbol: str
    hedge_setup_id: str
    live_setup_id: str
    trade_generation: int | str
    account_scope: str = "default"

    def normalized_symbol(self) -> str:
        return self.symbol.strip().upper()

    def storage_key(self) -> str:
        sym = self.normalized_symbol()
        hid = self.hedge_setup_id.replace("/", "_")
        sid = self.live_setup_id.replace("/", "_")
        return f"{sym}_{hid}_{sid}_tg{self.trade_generation}"