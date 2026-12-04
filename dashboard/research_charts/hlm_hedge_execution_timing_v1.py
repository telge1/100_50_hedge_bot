"""P1HF-G hedge open / partial TP wall-clock marks (audit JSON)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class HedgeExecutionTiming:
    marks: dict[str, float] = field(default_factory=dict)
    wall: dict[str, str] = field(default_factory=dict)

    def mark(self, name: str) -> None:
        import time

        self.marks[name] = time.perf_counter()
        self.wall[name] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    def to_dict(self) -> dict[str, Any]:
        return {"perf_marks": dict(self.marks), "wall_utc": dict(self.wall)}