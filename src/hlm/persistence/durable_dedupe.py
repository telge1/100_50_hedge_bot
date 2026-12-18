"""Durable execution id set (restart-safe; not the in-memory reconciliation registry)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DurableExecutionIdStore:
    """Mirrors ``PersistedExecDedupe`` intent — hydrated from ledger document."""

    _seen: set[str] = field(default_factory=set)

    @classmethod
    def from_ids(cls, ids: list[str]) -> DurableExecutionIdStore:
        store = cls()
        for eid in ids:
            s = str(eid or "").strip()
            if s:
                store._seen.add(s)
        return store

    def to_sorted_list(self) -> list[str]:
        return sorted(self._seen)

    def seen(self, exec_id: str) -> bool:
        return str(exec_id or "").strip() in self._seen

    def mark(self, exec_id: str) -> bool:
        eid = str(exec_id or "").strip()
        if not eid or eid in self._seen:
            return False
        self._seen.add(eid)
        return True

    def sync_from_fills(self, execution_ids: list[str]) -> int:
        """Ensure every persisted fill id is marked (restart hydration)."""
        added = 0
        for eid in execution_ids:
            if self.mark(eid):
                added += 1
        return added