"""P1HF-G hedge open / partial TP wall-clock marks (audit JSON)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class HedgeExecutionTiming:
    marks: dict[str, float] = field(default_factory=dict)
    wall: dict[str, str] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def mark(self, name: str) -> None:
        import time

        self.marks[name] = time.perf_counter()
        self.wall[name] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    def intervals_ms(self) -> dict[str, float]:
        """Non-overlapping spans between ordered perf marks (ms)."""
        if not self.marks:
            return {}
        ordered = sorted(self.marks.keys(), key=lambda k: self.marks[k])
        spans: dict[str, float] = {}
        prev_key = ordered[0]
        prev = self.marks[prev_key]
        for key in ordered[1:]:
            val = self.marks[key]
            spans[f"span_{prev_key}_to_{key}_ms"] = round((val - prev) * 1000.0, 2)
            prev_key = key
            prev = val
        spans["total_ms"] = round((self.marks[ordered[-1]] - self.marks[ordered[0]]) * 1000.0, 2)
        return spans

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "perf_marks": dict(self.marks),
            "wall_utc": dict(self.wall),
            "intervals_ms": self.intervals_ms(),
        }
        if self.meta:
            out["meta"] = dict(self.meta)
        return out