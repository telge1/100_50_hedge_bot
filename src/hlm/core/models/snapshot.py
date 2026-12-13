"""Typed views of central state snapshot output (derived, not authoritative storage)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class CentralStateSnapshot:
    schema: str
    main_state: str
    order_substates: Mapping[str, Any]
    flat_evidence: Mapping[str, Any]
    derivation_reasons: tuple[str, ...]
    legacy_main_state_hint: str
    dual_write_mismatch: bool

    @classmethod
    def from_legacy_dict(cls, raw: Mapping[str, Any]) -> CentralStateSnapshot:
        return cls(
            schema=str(raw.get("schema") or ""),
            main_state=str(raw.get("main_state") or ""),
            order_substates=dict(raw.get("order_substates") or {}),
            flat_evidence=dict(raw.get("flat_evidence") or {}),
            derivation_reasons=tuple(str(x) for x in (raw.get("derivation_reasons") or [])),
            legacy_main_state_hint=str(raw.get("legacy_main_state_hint") or ""),
            dual_write_mismatch=bool(raw.get("dual_write_mismatch")),
        )

    def to_comparable_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "main_state": self.main_state,
            "order_substates": dict(self.order_substates),
            "flat_evidence": dict(self.flat_evidence),
            "derivation_reasons": list(self.derivation_reasons),
            "legacy_main_state_hint": self.legacy_main_state_hint,
            "dual_write_mismatch": self.dual_write_mismatch,
        }