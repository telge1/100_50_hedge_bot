"""Machine-readable code/data dependency contract for BP-FIX canonical engine."""

from __future__ import annotations

from pathlib import Path
from typing import Any

_DASH = Path(__file__).resolve().parents[1]


def code_dependency_contract() -> dict[str, Any]:
    return {
        "engine_implementation": {
            "primary": "research_charts/dynamic_big_picture_v2.py",
            "functions": {
                "canonical_gaps": "canonical_gap_side()",
                "full_landscape_per_side": "landscape_side_metrics_v2()",
                "logical_origin": "origin_logical_v2_key()",
                "ema_warmup": "ema_5m_with_warmup()",
                "asof_loop": "run_big_picture_v2()",
                "rolling_deltas": "rolling_delta_v2()",
            },
        },
        "shared_v1_dependencies": {
            "module": "research_charts/dynamic_big_picture_v1.py",
            "functions": {
                "target_zones": "target_regions_from_landscape()",
                "zone_lifecycle": "ZoneTracker.update()",
                "bridges": "bridge_on_publication()",
                "landscape_states": "landscape_states()",
                "pd_primary_constant": "PD_PRIMARY (must match pd_contract=10)",
            },
            "explicitly_not_used_in_blind": ["phase_b_zone_outcomes", "run_big_picture (v1 EMA on grid only)"],
        },
        "narrative": {
            "module": "research_charts/bp_narrative_v2.py",
            "functions": {"paragraph": "paragraph_from_context()", "story": "build_story_v3()"},
            "event_dedup": "research_charts/bp_audit_v1.filter_events()",
        },
        "data_access_blind": {
            "pools": "PoolStateCache.members(decision_close, pd) via ClickHouse read-only",
            "candles": "ClickHouseResearchCandleSource.get_candles 5m from warmup_start to end",
            "causality": "causal_15m_decision_close() per 5m bar; publication only on dc change",
        },
        "data_access_evaluate_only": {
            "sealed_hashes": "phase_a_hashes.json from blind run",
            "optional_outcomes": "explicit path only in evaluate-sealed mode; never imported by blind",
        },
        "defaults": {
            "dedupe_micro_in_analyze": False,
            "rolling_bars_5m": [6, 12, 24],
            "ema_periods": [9, 20, 59, 200],
            "min_substantial_cluster_width_pct": "from v1 MIN_SUBSTANTIAL_CLUSTER_WIDTH_PCT",
        },
    }
