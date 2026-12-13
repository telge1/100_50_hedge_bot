"""Canonical execution audit integration (legacy authoritative).

``dashboard/research_charts/hlm_execution_trace_v1.py`` remains the sole execution
audit / JSONL trace writer when ``HLM_EXECUTION_TRACE_MODE`` is enabled.

This module documents field alignment only — no duplicate trace emission.
"""

from __future__ import annotations

# Shared correlation field names (do not invent IDs here).
TRACE_ID_FIELD = "trace_id"
TRADE_GENERATION_FIELD = "trade_generation"
LIVE_SETUP_ID_FIELD = "live_setup_id"
SYMBOL_FIELD = "symbol"

EXECUTION_TRACE_ENV_MODE = "HLM_EXECUTION_TRACE_MODE"
EXECUTION_TRACE_ENV_DIR = "HLM_EXECUTION_TRACE_DIR"