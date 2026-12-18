"""Session document views — isolation from shared mutable runtime dicts."""

from __future__ import annotations

from typing import Any, Mapping

from hlm.core.models.immutable_dict import ReadOnlySessionDocument


class TradingSessionView(ReadOnlySessionDocument):
    """Read-only trading session; legacy bridges receive copies only."""

    def trade_generation(self) -> int | None:
        raw = self.get("trade_generation")
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    def symbol(self) -> str:
        return str(self.get("symbol") or "").upper()

    def live_setup_id(self) -> str:
        return str(self.get("live_setup_id") or "")

    @classmethod
    def from_mapping(cls, doc: Mapping[str, Any] | dict[str, Any]) -> TradingSessionView:
        return cls(doc)