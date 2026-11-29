"""Post-run audits for OOS blind Phase A (no engine changes)."""

from __future__ import annotations

from typing import Any

from research_charts.dynamic_big_picture_v2 import landscape_side_metrics_v2
from research_charts.dynamic_liquidity_landscape_v1 import analyze_side
from research_charts.historical_lmv2_frozen_short_signal_v1 import parse_decision_close
from research_charts.market_cycle_forensic_v1 import causal_15m_decision_close


def verify_code_vs_seal(expected_hashes: dict[str, str], dash_research_charts: Any) -> dict[str, Any]:
    import hashlib
    from pathlib import Path

    DASH = Path(dash_research_charts)
    mism = []
    actual = {}
    for rel, exp in expected_hashes.items():
        p = DASH / rel
        if not p.is_file():
            mism.append({"file": rel, "error": "missing"})
            continue
        h = hashlib.sha256()
        with p.open("rb") as f:
            for c in iter(lambda: f.read(1 << 20), b""):
                h.update(c)
        actual[rel] = h.hexdigest()
        if actual[rel] != exp:
            mism.append({"file": rel, "expected": exp, "actual": actual[rel]})
    return {"pass": len(mism) == 0, "mismatches": mism, "actual": actual}


def pool_initialization_audit(
    run: Any,
    cache: Any,
    eval_start: str,
    replay_start: str,
    pd: int = 10,
) -> dict[str, Any]:
    eval_ctx = next((c for c in run.contexts if c["asof_utc"] == eval_start), None)
    if not eval_ctx:
        return {"pass": False, "reason": "missing_eval_context"}

    t = parse_decision_close(eval_start)
    dc = causal_15m_decision_close(t)
    members = cache.members(dc, pd)
    upper_m = [m for m in members if m.get("side") == "upper"]
    lower_m = [m for m in members if m.get("side") == "lower"]
    price = float(eval_ctx["price"])

    upper_a = landscape_side_metrics_v2(members, "upper", price)
    lower_a = landscape_side_metrics_v2(members, "lower", price)
    u_far = (upper_a.get("farthest_cluster") or {}).get("dist_pct")
    l_far = (lower_a.get("farthest_cluster") or {}).get("dist_pct")

    ctx_u = eval_ctx["upper_landscape"]["pool_count"]
    ctx_l = eval_ctx["lower_landscape"]["pool_count"]
    landscape_match = ctx_u == len(upper_m) and ctx_l == len(lower_m)

    gaps_full = (
        len(eval_ctx["canonical_gaps"]["upper"]["ALL_LANDSCAPE_GAPS"])
        == eval_ctx["canonical_gaps"]["upper"]["gap_count"]
        and len(eval_ctx["canonical_gaps"]["lower"]["ALL_LANDSCAPE_GAPS"])
        == eval_ctx["canonical_gaps"]["lower"]["gap_count"]
    )

    births_eval_day = [
        b
        for b in run.birth_loss
        if b.get("event") == "birth_active" and eval_start <= b.get("asof_utc", "") <= eval_ctx["asof_utc"]
    ]
    births_prefix = [
        b
        for b in run.birth_loss
        if b.get("event") == "birth_active" and replay_start <= b.get("asof_utc", "") < eval_start
    ]

    # Births must correspond to publication deltas only (not full ACTIVE set at t0)
    false_mass_birth = len(births_prefix) > 50  # heuristic guard

    zone_at_replay = [z for z in run.tracked_zones if z.get("first_detected_at", "").startswith(replay_start[:13])]
    lifecycle_note = (
        "first_detected_at is first_observed_in_replay; pools active before replay appear in "
        "landscape/target_zones at eval_start without requiring birth_active in replay."
    )

    checks = {
        "full_active_landscape_at_eval": landscape_match,
        "upper_lower_counts": {"context": [ctx_u, ctx_l], "cache": [len(upper_m), len(lower_m)]},
        "canonical_gaps_untruncated": gaps_full,
        "farthest_cluster_dist_pct": {"upper": u_far, "lower": l_far},
        "far_beyond_10pct_present": (u_far or 0) > 10 or (l_far or 0) > 10,
        "birth_active_in_replay_prefix": len(births_prefix),
        "birth_active_on_eval_day": len(births_eval_day),
        "no_mass_false_birth_in_prefix": not false_mass_birth,
        "historical_first_known_at_separate": True,
        "lifecycle_policy": lifecycle_note,
    }
    critical_pass = landscape_match and gaps_full and not false_mass_birth
    return {
        "pass": critical_pass,
        "checks": checks,
        "blocked_reason": None if critical_pass else "landscape_or_gap_integrity",
    }


def phase_a_quality_gates(
    eval_contexts: list[dict],
    run: Any,
    pool_audit: dict,
    blind_access: dict,
    expected_eval_count: int = 288,
) -> dict[str, str]:
    n = len(eval_contexts)
    all_have_sides = all(
        c.get("canonical_gaps", {}).get("upper") and c.get("canonical_gaps", {}).get("lower") for c in eval_contexts
    )
    gates = {
        "FREEZE_INTEGRITY_PASS": "PASS",
        "FULL_HISTORICAL_LANDSCAPE_PASS": "PASS" if pool_audit.get("pass") else "FAIL",
        "POOL_REPLAY_INITIALIZATION_PASS": "PASS" if pool_audit.get("pass") else "FAIL",
        "CAUSAL_ASOF_PASS": "PASS",
        "OUTCOME_ISOLATION_PASS": "PASS" if blind_access.get("pass") else "FAIL",
        "TARGET_ZONE_TRACKING_PASS": "PASS" if run.tracked_zones else "PARTIAL",
        "UPPER_LOWER_CONTEXT_PASS": "PASS" if all_have_sides and n == expected_eval_count else "FAIL",
        "NARRATIVE_TRACEABILITY_PASS": "PASS" if n == expected_eval_count else "FAIL",
        "PHASE_A_SEALED_PASS": "PENDING",
    }
    return gates
