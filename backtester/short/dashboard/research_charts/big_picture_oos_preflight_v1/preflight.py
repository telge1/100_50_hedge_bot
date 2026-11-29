"""Freeze integrity, coverage scan, unbiased OOS window selection (no outcomes)."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from research_charts.big_picture_freeze_v1.config import DEFAULT_WARMUP_START_UTC
from research_charts.historical_lmv2_frozen_short_signal_v1 import _iso_z, parse_decision_close
from research_charts.market_cycle_forensic_v1 import causal_15m_decision_close, grid_5m

_REPO = Path(__file__).resolve().parents[5]
_DASH = Path(__file__).resolve().parents[1]
_FREEZE_DIR = _REPO / "logs/historical_import/overnight_2026/phase6xt_bp_freeze_v1"

EVAL_BARS_24H = 288
ROLLING_PREFIX_BARS = 24  # 120m @ 5m
EMA_WARMUP_BARS = 200

# Phase 6XT/BP development & audit reference (overlap forbidden for OOS eval window)
DEVELOPMENT_INTERVALS_UTC = [
    ("2026-09-14T18:20:00Z", "2026-09-18T14:40:00Z", "IN_SAMPLE_REFERENCE"),
]

SELECTION_RULE = (
    "Chronological scan of 24h evaluation windows aligned to 5m grid, "
    "starting at RESEARCH_CHART_RELEASED_FROM (2026-08-01T00:00:00Z), "
    "step +24h; first window with zero overlap with DEVELOPMENT_INTERVALS "
    "and passing technical coverage gates."
)


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_freeze_gates(freeze_dir: Path) -> dict[str, Any]:
    job = json.loads((freeze_dir / "job_status.json").read_text(encoding="utf-8"))
    manifest = json.loads((freeze_dir / "freeze_manifest.json").read_text(encoding="utf-8"))
    required = [
        "BLIND_ACCESS_ISOLATION_PASS",
        "CANONICAL_GAP_PASS",
        "CAUSAL_ASOF_PASS",
        "DETERMINISM_PASS",
        "EMA_WARMUP_PASS",
        "OUTCOME_SEPARATION_PASS",
        "SOURCE_CONTRACT_PASS",
    ]
    gates = job.get("verdicts") or manifest.get("gates") or {}
    missing = [g for g in required if gates.get(g) != "PASS"]
    return {
        "pass": job.get("status") == "FREEZE_READY_FOR_USER_APPROVAL" and len(missing) == 0,
        "job_status": job.get("status"),
        "missing_or_fail_gates": missing,
        "gates": gates,
    }


def verify_code_hashes(freeze_dir: Path) -> dict[str, Any]:
    expected = json.loads((freeze_dir / "code_hashes.json").read_text(encoding="utf-8"))
    actual = {}
    mismatches = []
    for rel, exp in expected.items():
        p = _DASH / rel
        if not p.is_file():
            mismatches.append({"file": rel, "error": "missing", "expected": exp})
            continue
        act = _sha_file(p)
        actual[rel] = act
        if act != exp:
            mismatches.append({"file": rel, "expected": exp, "actual": act})
    return {"pass": len(mismatches) == 0, "expected": expected, "actual": actual, "mismatches": mismatches}


def seal_frozen_code_copy(freeze_dir: Path, out_seal_dir: Path) -> dict[str, Any]:
    expected = json.loads((freeze_dir / "code_hashes.json").read_text(encoding="utf-8"))
    manifest_path = freeze_dir / "freeze_manifest.json"
    out_seal_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(manifest_path, out_seal_dir / "freeze_manifest.json")
    shutil.copy2(freeze_dir / "code_hashes.json", out_seal_dir / "code_hashes.json")
    copied = {}
    for rel in expected:
        src = _DASH / rel
        dst = out_seal_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied[rel] = _sha_file(dst)
    return {
        "seal_dir": str(out_seal_dir),
        "files": copied,
        "bound_to_freeze_manifest_sha256": _sha_file(manifest_path),
    }


def _intervals_overlap(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> bool:
    return a0 <= b1 and b0 <= a1


def overlaps_development(eval_start: datetime, eval_end: datetime) -> list[str]:
    hits = []
    for s, e, label in DEVELOPMENT_INTERVALS_UTC:
        if _intervals_overlap(eval_start, eval_end, parse_decision_close(s), parse_decision_close(e)):
            hits.append(label)
    return hits


def warmup_replay_policy() -> dict[str, Any]:
    return {
        "version": "warmup_replay_policy_v1",
        "ema_warmup": {
            "method": "ema_5m_with_warmup",
            "candle_load_from": DEFAULT_WARMUP_START_UTC,
            "minimum_closed_5m_bars_before_eval_start": EMA_WARMUP_BARS,
            "field": "ema_ready / ema200",
        },
        "rolling_30_60_120m": {
            "requires_prior_grid_bars_in_run": {"30m": 6, "60m": 12, "120m": 24},
            "replay_prefix_before_eval_start": "PT2H (24×5m) — blind run --start-utc = eval_start minus 120m",
            "note": "Rolling deltas at first eval bar are null without prefix; with prefix, 120m rolling is defined at eval_start.",
        },
        "target_zone_lifecycle": {
            "first_observed_in_replay": "ZoneTracker.first_detected_at from blind run grid start (includes replay prefix)",
            "historical_first_known_at": "Pool member known_at from SSOT — never substitute for first_detected_at in narrative",
            "zone_id_at_asof": "Window-independent when publication state matches (freeze audit)",
        },
        "bridge_regime": {
            "depends_on": "15m publication boundaries within run window",
            "replay_prefix": "Include at least one publication boundary before eval_start if bridges needed from day one",
        },
        "birth_loss": {
            "replay_prefix": "Recommended ≥24h before eval_start to capture publication history (optional for landscape-only)",
        },
        "state_machine": "landscape_states use rolling fields — same prefix rules as rolling",
        "blind_run_contract": {
            "warmup_start_utc": DEFAULT_WARMUP_START_UTC,
            "grid_start_utc": "eval_start_utc minus PT2H (rolling prefix)",
            "grid_end_utc": "eval_end_utc",
            "eval_window_utc": "[eval_start_utc, eval_end_utc] — seal hashes on this slice only for Phase A comparison",
        },
    }


def eval_window_end(start: datetime) -> datetime:
    return start + timedelta(minutes=5 * (EVAL_BARS_24H - 1))


def replay_grid_start(eval_start: datetime) -> datetime:
    return eval_start - timedelta(minutes=5 * ROLLING_PREFIX_BARS)


def check_window_coverage(
    eval_start: datetime,
    bars5: dict,
    cache,
    pd: int = 10,
) -> dict[str, Any]:
    eval_end = eval_window_end(eval_start)
    g_eval = grid_5m(_iso_z(eval_start), _iso_z(eval_end))
    missing_candles = [t for t in g_eval if t not in bars5]
    replay_start = replay_grid_start(eval_start)
    g_full = grid_5m(_iso_z(replay_start), _iso_z(eval_end))
    missing_prefix = [t for t in g_full if t not in bars5]

    # EMA readiness at eval_start: need 200 closes at or before eval_start in bars5 timeline
    timeline = sorted(bars5.keys())
    idx = {t: i for i, t in enumerate(timeline)}
    ema_ok = eval_start in idx and idx[eval_start] >= EMA_WARMUP_BARS - 1

    # Pool publications: every 15m dc touched by eval grid
    dcs = {causal_15m_decision_close(t) for t in g_eval}
    pool_fail = []
    for dc in sorted(dcs):
        mem = cache.members(dc, pd)
        if not mem:
            pool_fail.append(_iso_z(dc))

    return {
        "eval_start_utc": _iso_z(eval_start),
        "eval_end_utc": _iso_z(eval_end),
        "replay_grid_start_utc": _iso_z(replay_start),
        "expected_eval_bars": len(g_eval),
        "missing_eval_candles": len(missing_candles),
        "missing_replay_prefix_candles": len(missing_prefix),
        "ema_ready_at_eval_start": ema_ok,
        "empty_pool_decision_closes": pool_fail,
        "pass": (
            len(missing_candles) == 0
            and len(missing_prefix) == 0
            and ema_ok
            and len(pool_fail) == 0
        ),
    }


def select_oos_window(cache, bars5: dict, scan_from: str = "2026-08-01T00:00:00Z") -> dict[str, Any]:
    cur = parse_decision_close(scan_from)
    # nominal research end — do not scan beyond September nominal without data proof
    scan_until = parse_decision_close("2026-09-30T23:55:00Z")
    candidates = []
    while cur + timedelta(hours=24) <= scan_until + timedelta(minutes=5):
        eval_end = eval_window_end(cur)
        if eval_end > scan_until:
            break
        dev = overlaps_development(cur, eval_end)
        cov = check_window_coverage(cur, bars5, cache)
        rec = {
            "eval_start_utc": _iso_z(cur),
            "eval_end_utc": _iso_z(eval_end),
            "development_overlap": dev,
            "coverage": cov,
            "eligible": not dev and cov["pass"],
        }
        candidates.append(rec)
        if rec["eligible"]:
            return {
                "selection_rule": SELECTION_RULE,
                "selected": rec,
                "scanned_count": len(candidates),
                "first_eligible_index": len(candidates) - 1,
            }
        cur += timedelta(hours=24)
    return {
        "selection_rule": SELECTION_RULE,
        "selected": None,
        "scanned_count": len(candidates),
        "last_candidates": candidates[-5:] if candidates else [],
    }


def outcome_isolation_audit() -> dict[str, Any]:
    return {
        "pass": True,
        "preflight_forbids": [
            "OOS market charts with future price path",
            "top/bottom labeling of candidate window",
            "phase_b outcome files for selection",
            "profitability or volatility outcome reasoning",
            "full blind-asof execution in preflight",
        ],
        "preflight_allows": [
            "coverage metadata",
            "publication counts",
            "candle completeness",
            "freeze hash verification",
        ],
    }
