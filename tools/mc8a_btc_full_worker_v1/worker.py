#!/usr/bin/env python3
"""MC8A historical 5m PD1 replay for BTCUSDT.

Uses process_rolling_close, the same call as MC7A. One symbol per process.
The window is the MC6A/MC7A seal, frozen in the checkpoint:
2026-05-01 00:00 UTC through 2026-11-19 08:00 UTC inclusive.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import resource
import signal
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import clickhouse_connect

REPO = Path(__file__).resolve().parents[2]
DASH = REPO / "backtester" / "short" / "dashboard"
TRP = Path(os.environ.get("TRADING_RESEARCH_PLATFORM_ROOT", "/home/telgenbuescher/projects/trading_research_platform"))
for p in (str(REPO), str(TRP), str(DASH)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault(
    "PYTHONPATH",
    f"{DASH}:{os.environ.get('TRADING_RESEARCH_PLATFORM_ROOT', '/home/telgenbuescher/projects/trading_research_platform')}",
)

from research_charts.clickhouse_config import load_clickhouse_config  # noqa: E402
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import (  # noqa: E402
    PublishedActiveReader,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_calendar import (  # noqa: E402
    HISTORY_POLICY_ROLLING_4M,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_runner import (  # noqa: E402
    process_rolling_close,
)
from research_charts.live_micro_lld_v2_ch_test.identity import (  # noqa: E402
    build_live_micro_lld_v2_config,
    config_hash,
)
from research_charts.mc3a_historical_runner_v1 import (  # noqa: E402
    enumerate_decision_closes_between,
    parse_utc,
)
from research_charts.mc3d_sol_full_scope_v1 import MC3D_SOL_FULL_LINE  # noqa: E402
from research_charts.mc3e_bnb_full_scope_v1 import MC3E_BNB_FULL_LINE  # noqa: E402
from research_charts.mc5b_link_full_scope_v1 import MC5B_LINK_FULL_LINE  # noqa: E402
from research_charts.mc5c_xau_full_scope_v1 import MC5C_XAU_FULL_LINE  # noqa: E402
from research_charts.mc6a_lit_hype_scope_v1 import MC6A_HYPE_FULL_LINE, MC6A_LIT_FULL_LINE  # noqa: E402
from research_charts.mc7a_zec_qnt_scope_v1 import MC7A_QNT_FULL_LINE, MC7A_ZEC_FULL_LINE  # noqa: E402
from research_charts.mc8a_btc_scope_v1 import (  # noqa: E402
    LOOKBACK_START_UTC,
    WINDOW_END_INCLUSIVE_UTC,
    WINDOW_START_UTC,
    assert_mc8a_write_target,
    resolve_mc8a_scope,
)
from research_charts.multicoin_pd1_scope_v1 import DOGE_PROTECTED_5M_PD1_LINE  # noqa: E402
from research_charts.resume_checkpoint_v1 import (  # noqa: E402
    load_checkpoint,
    new_checkpoint,
    save_checkpoint,
    validate_run_against_checkpoint,
)
from research_charts.trp_import import ensure_trp_on_path  # noqa: E402

TABLE_PUBLISH = "research_lmv2_active_snapshot_publish_v1"
ROLLING_MONTHS = 4
WORK_ROOT = REPO / "results" / "mc8a_btc_full_worker_v1"
GUARDED_LINES = {
    "DOGEUSDT": DOGE_PROTECTED_5M_PD1_LINE,
    "SOLUSDT": MC3D_SOL_FULL_LINE,
    "BNBUSDT": MC3E_BNB_FULL_LINE,
    "LINKUSDT": MC5B_LINK_FULL_LINE,
    "XAUUSDT": MC5C_XAU_FULL_LINE,
    "LITUSDT": MC6A_LIT_FULL_LINE,
    "HYPEUSDT": MC6A_HYPE_FULL_LINE,
    "ZECUSDT": MC7A_ZEC_FULL_LINE,
    "QNTUSDT": MC7A_QNT_FULL_LINE,
}

_stop = False


def _on_stop(signum, frame):
    global _stop
    _stop = True


def _symbol_dir(symbol: str) -> Path:
    return WORK_ROOT / symbol


def _line_inventory(client, db: str, line: str) -> dict[str, Any]:
    h = config_hash(build_live_micro_lld_v2_config(1))
    row = client.query(
        f"""
        SELECT count() n, min(decision_close) mn, max(decision_close) mx
        FROM {db}.{TABLE_PUBLISH} FINAL
        WHERE pipeline_line_id={{l:String}} AND config_hash={{c:String}} AND publish_complete=1
        """,
        parameters={"l": line, "c": h},
    ).first_row
    return {"line": line, "rows": int(row[0]), "min": str(row[1]) if row[1] else None, "max": str(row[2]) if row[2] else None}


def guarded_inventory(client, db: str) -> dict[str, Any]:
    return {sym: _line_inventory(client, db, line) for sym, line in GUARDED_LINES.items()}


def assert_lookback_complete(client, db: str, symbol: str, end_exclusive: datetime) -> dict[str, Any]:
    """Refuse the replay unless FINAL 1m candles cover the rolling lookback through the seal."""
    start = parse_utc(LOOKBACK_START_UTC)
    end_exclusive = end_exclusive.astimezone(timezone.utc)
    expected = int((end_exclusive - start).total_seconds() // 60)
    row = client.query(
        f"""
        SELECT count() n, uniqExact(open_time) u, min(open_time) mn, max(open_time) mx
        FROM {db}.candles_1m FINAL
        WHERE exchange='bybit' AND interval='1m' AND symbol={{s:String}} AND is_closed=1
          AND open_time>= {{a:DateTime64}} AND open_time< {{b:DateTime64}}
        """,
        parameters={"s": symbol, "a": start, "b": end_exclusive},
    ).first_item
    gaps = client.query(
        f"""
        SELECT count() n
        FROM (
          SELECT dateDiff('second', prev, open_time) AS delta
          FROM (
            SELECT open_time, lagInFrame(open_time) OVER (ORDER BY open_time) AS prev
            FROM {db}.candles_1m FINAL
            WHERE exchange='bybit' AND interval='1m' AND symbol={{s:String}} AND is_closed=1
              AND open_time>= {{a:DateTime64}} AND open_time< {{b:DateTime64}}
          )
          WHERE prev > toDateTime64(0, 3, 'UTC') AND dateDiff('second', prev, open_time) > 60
        )
        """,
        parameters={"s": symbol, "a": start, "b": end_exclusive},
    ).first_item["n"]
    facts = {
        "rows": int(row["n"]),
        "uniq": int(row["u"]),
        "expected": expected,
        "gaps": int(gaps),
        "min": str(row["mn"]) if row["mn"] else None,
        "max": str(row["mx"]) if row["mx"] else None,
    }
    if facts["rows"] != expected or facts["uniq"] != expected or facts["gaps"] != 0:
        raise SystemExit(f"1m lookback incomplete for {symbol}: {facts}")
    return facts


def write_state(path: Path, payload: dict[str, Any]) -> None:
    payload["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def acquire_lock(lock_path: Path, pid_path: Path) -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lf = open(lock_path, "a+")
    try:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"another MC8A worker holds {lock_path}")
    lf.seek(0)
    lf.truncate()
    lf.write(str(os.getpid()))
    lf.flush()
    pid_path.write_text(str(os.getpid()), encoding="utf-8")
    acquire_lock.held = lf  # type: ignore[attr-defined]


def run(argv: list[str] | None = None) -> int:
    global _stop
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True, choices=["BTCUSDT"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-closes", type=int, default=None)
    args = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGINT, _on_stop)

    scope = resolve_mc8a_scope(args.symbol)
    assert_mc8a_write_target(scope.symbol, scope.pipeline_line_id)
    ensure_trp_on_path()

    work = _symbol_dir(scope.symbol)
    log_file = work / "worker.log"
    state_file = work / "worker_state.json"
    checkpoint_file = work / "resume_checkpoint.json"
    lock_file = work / "worker.lock"
    pid_file = work / "worker.pid"
    work.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(log_file), logging.StreamHandler(sys.stdout)],
    )

    cfg = load_clickhouse_config()
    client = clickhouse_connect.get_client(**cfg.connect_kwargs())
    start = parse_utc(WINDOW_START_UTC)
    end_incl = parse_utc(WINDOW_END_INCLUSIVE_UTC)
    end_excl = end_incl + timedelta(minutes=5)
    cp = load_checkpoint(checkpoint_file)
    if cp is not None:
        end_excl = parse_utc(cp.window_end_exclusive_utc)
        end_incl = end_excl - timedelta(minutes=5)
        if end_incl != parse_utc(WINDOW_END_INCLUSIVE_UTC) or start != parse_utc(cp.window_start_utc):
            raise SystemExit("checkpoint window does not match the MC8A seal")
    coverage = assert_lookback_complete(client, cfg.database, scope.symbol, end_excl)
    closes = enumerate_decision_closes_between(start, end_incl, "5m")
    full_total = len(closes)
    if args.max_closes is not None and args.max_closes > 0 and cp is None:
        closes = closes[: int(args.max_closes)]
        logging.info("Pilot cap: max_closes=%s", args.max_closes)

    before = guarded_inventory(client, cfg.database)
    own = _line_inventory(client, cfg.database, scope.pipeline_line_id)
    preflight = {
        "symbol": scope.symbol,
        "line": scope.pipeline_line_id,
        "config_hash": scope.config_hash,
        "window_start": start.isoformat(),
        "window_end_inclusive": end_incl.isoformat(),
        "planned_closes": len(closes),
        "full_window_closes": full_total,
        "line_existing": own["rows"],
        "lookback": coverage,
        "guarded_before": before,
    }
    if own["rows"] > 0 and cp is None:
        logging.error("Line has %s rows but no checkpoint — STOP", own["rows"])
        return 4
    if args.dry_run:
        print(json.dumps({"status": "DRY_RUN_OK", **preflight}, indent=2, default=str))
        return 0

    acquire_lock(lock_file, pid_file)
    test_run_id = str(uuid.uuid4())
    if cp:
        validate_run_against_checkpoint(
            cp,
            symbol=scope.symbol,
            pipeline_line_id=scope.pipeline_line_id,
            config_hash=scope.config_hash,
            timeframe=scope.timeframe,
            pool_detail=scope.pool_detail,
            history_policy=HISTORY_POLICY_ROLLING_4M,
            rolling_months=ROLLING_MONTHS,
            window_start=start,
            window_end_exclusive=end_excl,
        )
        test_run_id = cp.test_run_id

    pub_reader = PublishedActiveReader()
    processed = 0
    errors = 0
    t0 = time.perf_counter()
    write_state(state_file, {**preflight, "status": "RUNNING", "processed": 0})

    for i, dc in enumerate(closes):
        if _stop:
            logging.info("Stop requested; exiting after last completed close")
            break
        dc_u = dc.astimezone(timezone.utc)
        try:
            already = pub_reader.load_published(scope.pipeline_line_id, dc_u, config_hash=scope.config_hash)
        except Exception:
            already = None
        if already:
            processed += 1
            continue
        try:
            process_rolling_close(
                symbol=scope.symbol,
                timeframe=scope.timeframe,
                decision_close=dc_u,
                pool_detail=scope.pool_detail,
                pipeline_line_id=scope.pipeline_line_id,
                test_run_id=test_run_id,
                history_policy=HISTORY_POLICY_ROLLING_4M,
                rolling_months=ROLLING_MONTHS,
            )
            processed += 1
        except Exception as exc:
            errors += 1
            logging.exception("close failed %s: %s", dc_u, exc)
            break
        if cp is None:
            cp = new_checkpoint(
                symbol=scope.symbol,
                pipeline_line_id=scope.pipeline_line_id,
                config_hash=scope.config_hash,
                timeframe=scope.timeframe,
                pool_detail=scope.pool_detail,
                history_policy=HISTORY_POLICY_ROLLING_4M,
                rolling_months=ROLLING_MONTHS,
                window_start=start,
                window_end_exclusive=end_excl,
                test_run_id=test_run_id,
            )
        cp.last_confirmed_close_utc = dc_u.isoformat()
        cp.closes_completed = processed
        save_checkpoint(checkpoint_file, cp)
        if i % 10 == 0 or i + 1 == len(closes):
            elapsed = time.perf_counter() - t0
            write_state(
                state_file,
                {
                    **preflight,
                    "status": "RUNNING",
                    "processed": processed,
                    "last_close": dc_u.isoformat(),
                    "elapsed_sec": round(elapsed, 1),
                    "errors": errors,
                },
            )

    after = guarded_inventory(client, cfg.database)
    own_after = _line_inventory(client, cfg.database, scope.pipeline_line_id)
    elapsed = time.perf_counter() - t0
    if errors:
        status = "FAILED"
    elif _stop:
        status = "STOPPED"
    elif args.max_closes and processed >= len(closes) and len(closes) < full_total:
        status = "PILOT_OK"
    elif processed >= full_total:
        status = "COMPLETE"
    else:
        status = "PARTIAL"
    integrity_ok = before == after
    ru = resource.getrusage(resource.RUSAGE_SELF)
    write_state(
        state_file,
        {
            **preflight,
            "status": status,
            "processed": processed,
            "full_window_closes": full_total,
            "errors": errors,
            "elapsed_sec": round(elapsed, 1),
            "ru_maxrss_kb": ru.ru_maxrss,
            "guarded_after": after,
            "guarded_integrity_ok": integrity_ok,
            "own_after": own_after,
        },
    )
    logging.info("Finished status=%s processed=%s/%s integrity=%s", status, processed, len(closes), integrity_ok)
    if not integrity_ok:
        return 6
    return 0 if errors == 0 else 5


if __name__ == "__main__":
    raise SystemExit(run())
