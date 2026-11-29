#!/usr/bin/env python3
"""LIT/HYPE 5m PD1 live publisher.

Resumes from the ClickHouse publish maximum on the MC6A line and calls
process_rolling_close. It does not recompute pools and it does not retarget
the sealed historical window.

Exclusivity is the same kernel flock the MC6A historical worker holds:
results/mc6a_lit_hype_full_worker_v1/<SYMBOL>/worker.lock.
The MC5K lock helper only accepts LINK/XAU and is not used here.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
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

from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import (  # noqa: E402
    UnpublishedSnapshotError,
)
from research_charts.mc6a_lit_hype_scope_v1 import (  # noqa: E402
    assert_mc6a_write_target,
    resolve_mc6a_scope,
)
from research_charts.multicoin_pd1_scope_v1 import PD1_CONFIG_HASH_5M  # noqa: E402

TABLE = "research_lmv2_active_snapshot_publish_v1"
WORK_ROOT = REPO / "results" / "mc6a_lit_hype_full_worker_v1"
STATE_ROOT = REPO / "results" / "mc6m_lit_hype_live_publisher_v1"
SYMBOLS = ("LITUSDT", "HYPEUSDT")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def historical_lock_path(symbol: str) -> Path:
    sym = symbol.strip().upper()
    if sym not in SYMBOLS:
        raise ValueError(f"unsupported symbol: {symbol}")
    return WORK_ROOT / sym / "worker.lock"


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def strict_tail(client, db: str, symbol: str) -> datetime | None:
    """Same clock as the LINK/XAU publisher: end of five consecutive FINAL 1m bars."""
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
            return _aware(chunk[-1] + timedelta(minutes=1))
    return None


def publish_max(client, db: str, line: str) -> datetime | None:
    mx = client.query(
        f"""
        SELECT max(decision_close) FROM {db}.{TABLE} FINAL
        WHERE pipeline_line_id={{l:String}}
          AND config_hash={{c:String}}
          AND publish_complete=1
        """,
        parameters={"l": line, "c": PD1_CONFIG_HASH_5M},
    ).first_row[0]
    if not mx:
        return None
    return _aware(mx)


def _client():
    import clickhouse_connect
    from research_charts.clickhouse_config import load_clickhouse_config

    cfg = load_clickhouse_config()
    return cfg, clickhouse_connect.get_client(**cfg.connect_kwargs())


def _pending(pub: datetime | None, tail: datetime | None) -> list[datetime]:
    if pub is None or tail is None or tail <= pub:
        return []
    from research_charts.mc3a_historical_runner_v1 import enumerate_decision_closes_between

    return enumerate_decision_closes_between(pub + timedelta(minutes=5), tail, "5m")


def status_report(symbol: str) -> dict:
    scope = resolve_mc6a_scope(symbol)
    assert_mc6a_write_target(scope.symbol, scope.pipeline_line_id)
    if scope.config_hash != PD1_CONFIG_HASH_5M:
        raise SystemExit("PD1 config_hash drift")
    cfg, client = _client()
    pub = publish_max(client, cfg.database, scope.pipeline_line_id)
    tail = strict_tail(client, cfg.database, scope.symbol)
    pending = _pending(pub, tail)
    return {
        "mode": "STATUS_READONLY",
        "symbol": scope.symbol,
        "pipeline_line_id": scope.pipeline_line_id,
        "config_hash": scope.config_hash,
        "publish_max": pub.isoformat() if pub else None,
        "strict_5m_tail": tail.isoformat() if tail else None,
        "next_close": pending[0].isoformat() if pending else None,
        "pending_closes": len(pending),
        "lock_path": str(historical_lock_path(scope.symbol)),
        "armed": False,
    }


def _argv(pid: int) -> list[str]:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return [part.decode("utf-8", "replace") for part in raw.split(b"\x00") if part]


def _refuse_other_writers(symbol: str) -> None:
    me = os.getpid()
    markers = (
        "tools/mc6a_lit_hype_full_worker_v1/worker.py",
        "tools/mc6m_lit_hype_live_publisher_v1/publisher.py",
    )
    for pid_dir in Path("/proc").iterdir():
        if not pid_dir.name.isdigit():
            continue
        pid = int(pid_dir.name)
        if pid == me:
            continue
        argv = _argv(pid)
        if symbol not in argv:
            continue
        if any(arg.endswith(marker) for arg in argv for marker in markers):
            raise SystemExit(f"another {symbol} PD1 writer is alive pid={pid}")


def _hold_historical_lock(symbol: str):
    path = historical_lock_path(symbol)
    path.parent.mkdir(parents=True, exist_ok=True)
    lf = open(path, "a+")
    try:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lf.close()
        raise SystemExit(f"MC6A worker.lock is already held: {path}")
    lf.seek(0)
    lf.truncate()
    lf.write(str(os.getpid()))
    lf.flush()
    path.with_name("worker.pid").write_text(str(os.getpid()), encoding="utf-8")
    return lf


def _write_state(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def arm(symbol: str, poll_sec: float) -> int:
    scope = resolve_mc6a_scope(symbol)
    assert_mc6a_write_target(scope.symbol, scope.pipeline_line_id)
    if scope.config_hash != PD1_CONFIG_HASH_5M:
        raise SystemExit("PD1 config_hash drift")
    _refuse_other_writers(scope.symbol)
    from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import PublishedActiveReader
    from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_calendar import HISTORY_POLICY_ROLLING_4M
    from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_runner import process_rolling_close
    from research_charts.trp_import import ensure_trp_on_path

    ensure_trp_on_path()
    cfg, client = _client()
    reader = PublishedActiveReader()
    test_run_id = str(uuid.uuid4())
    state_path = STATE_ROOT / scope.symbol / "publisher_state.json"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    lock = _hold_historical_lock(scope.symbol)
    assert lock is not None
    last_attempt: datetime | None = None
    while True:
        pub = publish_max(client, cfg.database, scope.pipeline_line_id)
        tail = strict_tail(client, cfg.database, scope.symbol)
        if pub is None or tail is None:
            raise SystemExit("missing publish max or strict 5m tail; refusing to invent a start")
        todo = _pending(pub, tail)
        if not todo:
            _write_state(
                state_path,
                {
                    "status": "LIVE",
                    "symbol": scope.symbol,
                    "pipeline_line_id": scope.pipeline_line_id,
                    "config_hash": scope.config_hash,
                    "publish_max": pub.isoformat(),
                    "strict_5m_tail": tail.isoformat(),
                    "pending_closes": 0,
                    "errors": 0,
                    "updated_at_utc": _utcnow().isoformat(),
                },
            )
            time.sleep(poll_sec)
            last_attempt = None
            continue
        dc = todo[0].astimezone(timezone.utc)
        if last_attempt == dc:
            raise SystemExit(f"publish max did not advance past {dc.isoformat()}")
        last_attempt = dc
        try:
            reader.load_published(scope.pipeline_line_id, dc, config_hash=scope.config_hash)
        except UnpublishedSnapshotError:
            process_rolling_close(
                symbol=scope.symbol,
                timeframe="5m",
                decision_close=dc,
                pool_detail=1,
                pipeline_line_id=scope.pipeline_line_id,
                test_run_id=test_run_id,
                history_policy=HISTORY_POLICY_ROLLING_4M,
                rolling_months=4,
            )
            logging.info("published %s %s", scope.symbol, dc.isoformat())
        _write_state(
            state_path,
            {
                "status": "CATCHING_UP",
                "symbol": scope.symbol,
                "pipeline_line_id": scope.pipeline_line_id,
                "config_hash": scope.config_hash,
                "last_close": dc.isoformat(),
                "publish_max_before": pub.isoformat(),
                "strict_5m_tail": tail.isoformat(),
                "pending_before": len(todo),
                "errors": 0,
                "updated_at_utc": _utcnow().isoformat(),
            },
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True, choices=list(SYMBOLS))
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--arm", action="store_true")
    ap.add_argument("--poll-sec", type=float, default=20.0)
    args = ap.parse_args(argv)
    if args.arm and args.status:
        raise SystemExit("pass only one of --status or --arm")
    if args.poll_sec <= 0:
        raise SystemExit("--poll-sec must be positive")
    if not args.arm:
        print(json.dumps(status_report(args.symbol), indent=2))
        return 0
    return arm(args.symbol, args.poll_sec)


if __name__ == "__main__":
    raise SystemExit(main())
