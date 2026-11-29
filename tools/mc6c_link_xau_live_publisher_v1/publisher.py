#!/usr/bin/env python3
"""Isolated LINK/XAU 5m PD1 live publisher. Not installed and not started by MC6C.

Publishes only with --arm. The default --status path only reads ClickHouse.

The timestamp clock is the MC5K clock already stored on these lines:
decision_close is the end of five consecutive FINAL 1m candles
(last open + 1 minute). It is not the MC4 bucket-open clock.
The pipeline id is the MC5B/MC5C line, not the stale jan_nov id in the
pools copy of multicoin_pd1_scope_v1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DASH = REPO / "backtester" / "short" / "dashboard"
TRP = Path(os.environ.get("TRADING_RESEARCH_PLATFORM_ROOT", "/home/telgenbuescher/projects/trading_research_platform"))
for p in (str(REPO), str(TRP), str(DASH)):
    if p not in sys.path:
        sys.path.insert(0, p)

from research_charts.mc5b_link_full_scope_v1 import MC5B_LINK_FULL_LINE  # noqa: E402
from research_charts.mc5c_xau_full_scope_v1 import MC5C_XAU_FULL_LINE  # noqa: E402
from research_charts.multicoin_pd1_scope_v1 import PD1_CONFIG_HASH_5M  # noqa: E402

LINES = {
    "LINKUSDT": MC5B_LINK_FULL_LINE,
    "XAUUSDT": MC5C_XAU_FULL_LINE,
}
STALE_LINES = {
    "historical_mixed_frozen_link_jan_nov_2026_v1_5mpd1_v1",
    "historical_mixed_frozen_xau_jan_nov_2026_v1_5mpd1_v1",
}
TABLE = "research_lmv2_active_snapshot_publish_v1"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def strict_tail(client, db: str, symbol: str) -> datetime | None:
    rows = [
        r[0]
        for r in client.query(
            f"""
            SELECT open_time FROM {db}.candles_1m FINAL
            WHERE exchange='bybit' AND symbol={{s:String}} AND is_closed=1
            ORDER BY open_time DESC LIMIT 30
            """,
            parameters={"s": symbol},
        ).result_rows
    ]
    rows.sort()
    for i in range(len(rows) - 5, -1, -1):
        chunk = rows[i : i + 5]
        if all((chunk[j + 1] - chunk[j]).total_seconds() == 60 for j in range(4)):
            close = chunk[-1] + timedelta(minutes=1)
            if close.tzinfo is None:
                close = close.replace(tzinfo=timezone.utc)
            return close.astimezone(timezone.utc)
    return None


def publish_max(client, db: str, line: str) -> datetime | None:
    mx = client.query(
        f"""
        SELECT max(decision_close) FROM {db}.{TABLE} FINAL
        WHERE pipeline_line_id={{l:String}} AND config_hash={{c:String}} AND publish_complete=1
        """,
        parameters={"l": line, "c": PD1_CONFIG_HASH_5M},
    ).first_row[0]
    if not mx:
        return None
    if mx.tzinfo is None:
        mx = mx.replace(tzinfo=timezone.utc)
    return mx.astimezone(timezone.utc)


def status_report(symbol: str) -> dict:
    if symbol == "XAUTUSDT":
        raise SystemExit("XAUTUSDT is a different instrument and is refused")
    line = LINES[symbol]
    if line in STALE_LINES:
        raise SystemExit(f"refusing stale line {line}")
    import clickhouse_connect
    from research_charts.clickhouse_config import load_clickhouse_config
    from research_charts.mc3a_historical_runner_v1 import enumerate_decision_closes_between

    cfg = load_clickhouse_config()
    client = clickhouse_connect.get_client(**cfg.connect_kwargs())
    pub = publish_max(client, cfg.database, line)
    tail = strict_tail(client, cfg.database, symbol)
    pending: list[str] = []
    if pub and tail and tail > pub:
        pending_dt = enumerate_decision_closes_between(pub + timedelta(minutes=5), tail, "5m")
        pending = [d.isoformat() for d in pending_dt]
    return {
        "mode": "STATUS_READONLY",
        "symbol": symbol,
        "pipeline_line_id": line,
        "config_hash": PD1_CONFIG_HASH_5M,
        "publish_max": pub.isoformat() if pub else None,
        "strict_5m_tail": tail.isoformat() if tail else None,
        "next_close": pending[0] if pending else None,
        "pending_closes": len(pending),
        "armed": False,
    }


def _refuse_if_loop_alive(symbol: str) -> None:
    if symbol != "XAUUSDT":
        return
    root = Path("/proc")
    for pid_dir in root.iterdir():
        if not pid_dir.name.isdigit():
            continue
        try:
            cmd = (pid_dir / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "mc5k_incremental_pd1_catchup_v1.py --symbol XAUUSDT" in cmd and "while true" in cmd:
            raise SystemExit(f"XAU empty-loop still alive pid={pid_dir.name}; not arming")


def arm(symbol: str, poll_sec: float) -> int:
    line = LINES[symbol]
    _refuse_if_loop_alive(symbol)
    import importlib.util

    mc5k_file = REPO / "tools" / "mc5k_incremental_pd1_catchup_v1.py"
    spec = importlib.util.spec_from_file_location("mc5k_incremental_pd1_catchup_v1", mc5k_file)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {mc5k_file}")
    mc5k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc5k)
    mc5k_lock_path = mc5k.mc5k_lock_path
    mc5k_single_worker_lock = mc5k.mc5k_single_worker_lock
    from research_charts.mc3a_historical_runner_v1 import enumerate_decision_closes_between
    from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import PublishedActiveReader
    from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_calendar import HISTORY_POLICY_ROLLING_4M
    from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_runner import process_rolling_close
    from research_charts.trp_import import ensure_trp_on_path
    import clickhouse_connect
    from research_charts.clickhouse_config import load_clickhouse_config

    ensure_trp_on_path()
    cfg = load_clickhouse_config()
    client = clickhouse_connect.get_client(**cfg.connect_kwargs())
    reader = PublishedActiveReader()
    test_run_id = str(uuid.uuid4())
    state_path = REPO / "results" / "mc6c_link_xau_live_publisher_v1" / symbol / "publisher_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    lock = mc5k_lock_path(symbol, line)
    with mc5k_single_worker_lock(lock):
        while True:
            pub = publish_max(client, cfg.database, line)
            tail = strict_tail(client, cfg.database, symbol)
            if pub is None or tail is None:
                raise SystemExit("missing publish or strict tail")
            todo = []
            if tail > pub:
                todo = enumerate_decision_closes_between(pub + timedelta(minutes=5), tail, "5m")
            if not todo:
                payload = {
                    "status": "WAITING",
                    "symbol": symbol,
                    "pipeline_line_id": line,
                    "publish_max": pub.isoformat(),
                    "strict_5m_tail": tail.isoformat(),
                    "pending_closes": 0,
                    "updated_at_utc": _utcnow().isoformat(),
                }
                state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
                time.sleep(poll_sec)
                continue
            dc = todo[0].astimezone(timezone.utc)
            try:
                reader.load_published(line, dc, config_hash=PD1_CONFIG_HASH_5M)
            except Exception:
                process_rolling_close(
                    symbol=symbol,
                    timeframe="5m",
                    decision_close=dc,
                    pool_detail=1,
                    pipeline_line_id=line,
                    test_run_id=test_run_id,
                    history_policy=HISTORY_POLICY_ROLLING_4M,
                    rolling_months=4,
                )
            payload = {
                "status": "PUBLISHED",
                "symbol": symbol,
                "pipeline_line_id": line,
                "last_close": dc.isoformat(),
                "pending_before": len(todo),
                "updated_at_utc": _utcnow().isoformat(),
            }
            state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True, choices=sorted(LINES))
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--arm", action="store_true", help="Hold the MC5K flock and publish. Do not pass until the handover says so.")
    ap.add_argument("--poll-sec", type=float, default=20.0)
    args = ap.parse_args(argv)
    if args.arm and args.status:
        raise SystemExit("pass only one of --status or --arm")
    if not args.arm:
        print(json.dumps(status_report(args.symbol), indent=2))
        return 0
    return arm(args.symbol, args.poll_sec)


if __name__ == "__main__":
    raise SystemExit(main())
