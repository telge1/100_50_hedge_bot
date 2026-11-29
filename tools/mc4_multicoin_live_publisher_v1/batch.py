"""CH tail helpers + rolling batch publish for MC4 symbols."""

from __future__ import annotations

import resource
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import clickhouse_connect

REPO = Path(__file__).resolve().parents[2]
DASH = REPO / "backtester" / "short" / "dashboard"

import sys

sys.path.insert(0, str(DASH))

from research_charts.clickhouse_config import load_clickhouse_config  # noqa: E402
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.close_sequence import (  # noqa: E402
    missing_closes,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import (  # noqa: E402
    PublishedActiveReader,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_runner import (  # noqa: E402
    run_rolling_controlled_pipeline,
)
from research_charts.mc3a_historical_runner_v1 import align_5m_close  # noqa: E402
from research_charts.multicoin_pd1_scope_v1 import (  # noqa: E402
    assert_safe_write_target,
    resolve_multicoin_pd1_scope,
)
from research_charts.trp_import import ensure_trp_on_path  # noqa: E402

ensure_trp_on_path()

from common import POOL_DETAIL, TABLE_PUBLISH, TIMEFRAME, assert_mc4_symbol  # noqa: E402


def _client():
    cfg = load_clickhouse_config()
    return cfg, clickhouse_connect.get_client(**cfg.connect_kwargs())


def last_closed_5m_decision_close(client, db: str, symbol: str) -> datetime:
    row = client.query(
        f"""
        SELECT max(open_time) AS mx FROM {db}.candles_1m FINAL
        WHERE symbol = {{s:String}} AND is_closed = 1
        """,
        parameters={"s": symbol},
    ).first_item
    mx: datetime = row["mx"]
    if mx.tzinfo is None:
        mx = mx.replace(tzinfo=timezone.utc)
    t = align_5m_close(mx)
    step = timedelta(minutes=5)
    for _ in range(12):
        bucket = t
        n = client.query(
            f"""
            SELECT count() AS n FROM {db}.candles_1m FINAL
            WHERE symbol = {{s:String}} AND is_closed = 1
              AND open_time >= {{b:DateTime64(3, 'UTC')}}
              AND open_time < {{e:DateTime64(3, 'UTC')}}
            """,
            parameters={"s": symbol, "b": bucket, "e": bucket + step},
        ).first_item["n"]
        if int(n) >= 5:
            return bucket
        t -= step
    raise RuntimeError("no complete 5m bucket found")


def line_inventory(client, db: str, line_id: str, cfg_h: str) -> dict[str, Any]:
    pub = client.query(
        f"""
        SELECT count() n, min(decision_close) mn, max(decision_close) mx,
               sum(cityHash64(publish_id, snapshot_id, active_state_fingerprint)) fp_mix
        FROM {db}.{TABLE_PUBLISH} FINAL
        WHERE pipeline_line_id = {{l:String}} AND config_hash = {{c:String}} AND publish_complete = 1
        """,
        parameters={"l": line_id, "c": cfg_h},
    ).first_item
    return {
        "pipeline_line_id": line_id,
        "config_hash": cfg_h,
        "publish_count": int(pub["n"]),
        "min_decision_close": str(pub["mn"]),
        "max_decision_close": str(pub["mx"]),
        "fingerprint_mix": int(pub["fp_mix"] or 0),
    }


def run_batch(
    symbol: str,
    closes: list[datetime],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    sym = assert_mc4_symbol(symbol)
    scope = resolve_multicoin_pd1_scope(sym)
    assert_safe_write_target(sym, scope.pipeline_line_id)
    cfg, client = _client()
    inv_before = line_inventory(client, cfg.database, scope.pipeline_line_id, scope.config_hash)
    if dry_run:
        from research_charts.live_micro_lld_v2_ch_test.active_snapshot.extract import (  # noqa: E402
            build_active_state_at_decision_close,
        )
        from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_calendar import (  # noqa: E402
            HISTORY_POLICY_ROLLING_4M,
            rolling_history_from_close,
        )

        sample = closes[:3] + closes[-1:]
        ok = []
        for dc in sample:
            hf = rolling_history_from_close(dc, 4)
            st, _, _ = build_active_state_at_decision_close(
                sym, TIMEFRAME, hf, dc, pool_detail=POOL_DETAIL, history_policy=HISTORY_POLICY_ROLLING_4M
            )
            ok.append({"decision_close": dc.isoformat(), "active_count": st.active_pool_count})
        return {"dry_run": True, "closes_in_batch": len(closes), "samples": ok, "inventory_before": inv_before}

    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    result = run_rolling_controlled_pipeline(
        symbol=sym,
        timeframe=TIMEFRAME,
        pool_detail=POOL_DETAIL,
        decision_closes=closes,
        pipeline_line_id=scope.pipeline_line_id,
    )
    elapsed = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    inv_after = line_inventory(client, cfg.database, scope.pipeline_line_id, scope.config_hash)
    reader = PublishedActiveReader()
    published = reader.list_published_closes(scope.pipeline_line_id, config_hash=scope.config_hash)
    miss = missing_closes(closes, published)
    return {
        "symbol": sym,
        "pipeline_line_id": scope.pipeline_line_id,
        "closes_in_batch": len(closes),
        "closes_processed": len(closes) - len(miss),
        "missing_in_batch": len(miss),
        "errors": list(result.errors or []),
        "stopped_early": bool(result.stopped_early),
        "elapsed_sec": round(elapsed, 3),
        "ru_maxrss_kb": int((ru1.ru_maxrss - ru0.ru_maxrss) or ru1.ru_maxrss),
        "inventory_before": inv_before,
        "inventory_after": inv_after,
    }
