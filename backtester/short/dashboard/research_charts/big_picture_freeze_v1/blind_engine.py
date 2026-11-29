"""Outcome-blind big-picture execution (Phase A only)."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

from research_charts.big_picture_freeze_v1.config import RunConfig
from research_charts.bp_audit_v1 import filter_events
from research_charts.bp_narrative_v2 import build_story_v3
from research_charts.clickhouse_config import load_clickhouse_config
from research_charts.clickhouse_source import ClickHouseResearchCandleSource
from research_charts.dynamic_big_picture_v2 import regression_tests, run_big_picture_v2
from research_charts.dynamic_liquidity_landscape_v1 import PoolStateCache
from research_charts.historical_lmv2_frozen_short_signal_v1 import parse_decision_close
from research_charts.market_cycle_forensic_v1 import grid_5m, resample_5m_from_candles

# Outcome / Phase-B symbols must not be imported here (enforced by blind_access_audit).


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _wjson(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")


def _jsonl(p: Path, rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")


def _wcsv(p: Path, rows: list[dict]) -> None:
    if not rows:
        return
    fn = sorted({k for r in rows for k in r})
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fn, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def load_bars5(cfg: RunConfig) -> dict:
    src = ClickHouseResearchCandleSource()
    t0 = parse_decision_close(cfg.warmup_start_utc)
    t1 = parse_decision_close(cfg.end_utc) + timedelta(minutes=5)
    return resample_5m_from_candles(src.get_candles(cfg.symbol, "5m", start=t0, end=t1))


def run_blind_asof(cache: PoolStateCache, cfg: RunConfig, bars5: dict) -> Any:
    cfg.validate()
    grid = grid_5m(cfg.start_utc, cfg.end_utc)
    grid = [g for g in grid if g in bars5]
    return run_big_picture_v2(cache, grid, bars5)


def write_blind_payloads(out: Path, run: Any, cfg: RunConfig) -> dict[str, str]:
    """Write sealed Phase-A payloads; return file hashes."""
    _jsonl(out / "canonical_asof_contexts_5m.jsonl", run.contexts)
    _wcsv(out / "canonical_landscape_metrics.csv", run.metrics_rows)
    _jsonl(out / "canonical_gap_landscape.jsonl", run.gap_landscape)
    _wcsv(out / "logical_origin_metrics.csv", run.logical_origin_rows)
    _wcsv(out / "corrected_price_ema_baseline.csv", run.baseline)

    events: list[dict] = []
    for c in run.contexts:
        if c.get("publication_event"):
            events.append({"asof_utc": c["asof_utc"], "type": "POOL_PUBLICATION"})
        for conf in [x for x in run.confirmations if x["asof_utc"] == c["asof_utc"]]:
            events.append({**conf, "type": "ZONE_TOUCH"})
    filtered, dedup = filter_events(events)
    _jsonl(out / "narrative_events_filtered.jsonl", filtered)
    _wjson(out / "narrative_event_dedup_audit.json", dedup)
    story = build_story_v3(run.contexts, filtered)
    (out / "big_picture_market_story_v3.md").write_text(story, encoding="utf-8")

    phase_files = [
        "canonical_asof_contexts_5m.jsonl",
        "canonical_landscape_metrics.csv",
        "canonical_gap_landscape.jsonl",
        "corrected_price_ema_baseline.csv",
    ]
    _wjson(out / "phase_a_manifest.json", {"sealed": True, "config": cfg.__dict__, "files": phase_files})
    hashes = {f: _sha_file(out / f) for f in phase_files}
    _wjson(out / "phase_a_hashes.json", hashes)
    _wjson(out / "fix_regression_tests.json", regression_tests(run))
    return hashes


def open_pool_cache():
    cfg = load_clickhouse_config()
    import clickhouse_connect

    client = clickhouse_connect.get_client(**cfg.connect_kwargs())
    return client, PoolStateCache(client, cfg.database)
