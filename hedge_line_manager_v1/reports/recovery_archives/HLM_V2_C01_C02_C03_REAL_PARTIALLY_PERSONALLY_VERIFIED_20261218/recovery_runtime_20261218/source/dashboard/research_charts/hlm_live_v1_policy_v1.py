"""HLM V1 user policy gates (P5B) — mock / dev only."""

from __future__ import annotations

import os


def v1_user_policy_enabled() -> bool:
    """P5B decisions active when mock execution or explicit V1 policy flag is on."""
    if os.environ.get("HLM_LIVE_V1_POLICY", "").strip() == "1":
        return True
    return os.environ.get("HLM_LIVE_MOCK_EXECUTION", "").strip() == "1"


def v1_funding_ignored_label() -> str:
    return "combined_be_excludes_funding_v1"