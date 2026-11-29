"""Draft big-picture detector — parameterized window, no hardcoded September levels."""

from __future__ import annotations

from typing import Any

from research_charts.dynamic_big_picture_v1 import landscape_states


class BigPictureDetector:
    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}

    def landscape_state_labels(self, upper: dict, lower: dict, price: float, rebuild: dict) -> list[str]:
        return landscape_states(upper, lower, price, rebuild)
