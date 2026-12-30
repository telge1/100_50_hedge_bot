#!/usr/bin/env python3
"""Measure 30m PD1 window_service cold/warm (READ-ONLY)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import sys

DASH = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DASH.parent))
sys.path.insert(0, str(DASH))

from pd1_landscape_viewer_v1.window_response_cache_v1 import clear_cache_for_tests
from pd1_landscape_viewer_v1.window_service_v1 import get_landscape_window_response, service_cache_stats

OUT = DASH / "logs/benchmark_30m_pd1_window_perf_v1.json"
TF = "30m"


def bench(from_utc: str, to_utc: str) -> dict:
    t0 = time.perf_counter()
    p = get_landscape_window_response(
        from_utc=from_utc,
        to_utc=to_utc,
        timeframe=TF,
        pool_detail=1,
        response_mode="exact_origin_v1",
    )
    wall = (time.perf_counter() - t0) * 1000
    rc = p.get("response_cache") or {}
    return {
        "from": from_utc,
        "to": to_utc,
        "wall_ms": round(wall, 1),
        "cache_hit": bool(rc.get("hit")),
        "timing_ms": p.get("timing_ms") or {},
        "pool_count": len(p.get("pools") or []),
    }


def main() -> None:
    clear_cache_for_tests()
    scenarios = []
    specs = [
        ("24h_first", "2026-09-07T00:00:00Z", "2026-09-08T00:00:00Z"),
        ("24h_repeat", "2026-09-07T00:00:00Z", "2026-09-08T00:00:00Z"),
        ("pan_+1h", "2026-09-07T01:00:00Z", "2026-09-08T01:00:00Z"),
        ("7d_chunk", "2026-09-01T00:00:00Z", "2026-09-03T23:55:00Z"),
        ("30d_a", "2026-08-10T00:00:00Z", "2026-08-12T23:55:00Z"),
        ("30d_b", "2026-08-13T00:00:00Z", "2026-08-15T23:55:00Z"),
    ]
    for label, f, t in specs:
        if label.startswith("24h_repeat") or label.startswith("pan"):
            pass
        else:
            clear_cache_for_tests()
        row = bench(f, t)
        row["label"] = label
        scenarios.append(row)
    report = {
        "timeframe": TF,
        "scenarios": scenarios,
        "cache_stats": service_cache_stats(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
