"""P1HF-L — initial hedge scope blocks unauthorized worker writes."""

from __future__ import annotations

import os

import pytest


def test_initial_scope_blocks_legacy_worker_paths(monkeypatch):
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.delenv("HLM_HEDGE_EXECUTION_SCOPE", raising=False)
    from research_charts.hlm_hedge_execution_scope_v1 import (
        hedge_deferred_line_action_allowed,
        hedge_scope_is_initial_p1hfg_only,
        hedge_worker_legacy_dependent_writes_allowed,
    )

    assert hedge_scope_is_initial_p1hfg_only() is True
    assert hedge_worker_legacy_dependent_writes_allowed() is False
    assert hedge_deferred_line_action_allowed("hedge_open_50") is True
    assert hedge_deferred_line_action_allowed("re_hedge_50") is False
    assert hedge_deferred_line_action_allowed("hedge_close_rest") is False


def test_scope_off_allows_legacy_when_not_initial(monkeypatch):
    monkeypatch.delenv("HLM_HEDGE_EXECUTION_ENABLED", raising=False)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "full")
    from research_charts.hlm_hedge_execution_scope_v1 import hedge_worker_legacy_dependent_writes_allowed

    assert hedge_worker_legacy_dependent_writes_allowed() is True