#!/usr/bin/env python3
"""MC4 — SOLUSDT / BNBUSDT 5m PD1 catch-up + live publisher."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DASH = REPO / "backtester" / "short" / "dashboard"
LIVE_TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(DASH))
sys.path.insert(0, str(LIVE_TOOL))

from research_charts.trp_import import ensure_trp_on_path  # noqa: E402

ensure_trp_on_path()

from research_charts.live_micro_lld_v2_ch_test.active_snapshot.published_reader import (  # noqa: E402
    PublishedActiveReader,
)
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_runner import (  # noqa: E402
    extended_oracle_check,
    process_rolling_close,
)
from research_charts.mc3a_historical_runner_v1 import parse_utc  # noqa: E402
from research_charts.multicoin_pd1_scope_v1 import resolve_multicoin_pd1_scope  # noqa: E402

from batch import _client, last_closed_5m_decision_close, line_inventory, run_batch  # noqa: E402
from common import (  # noqa: E402
    POOL_DETAIL,
    REPO,
    TIMEFRAME,
    acquire_lock,
    assert_mc4_symbol,
    collector_status,
    load_checkpoint,
    pending_closes,
    pending_closes_after,
    publish_lag_seconds,
    read_state,
    save_checkpoint,
    strict_5m_bucket_complete,
    work_root,
    write_state,
)

_stop = False


def _on_stop(signum, frame) -> None:
    global _stop
    _stop = True


def _setup_logging(symbol: str) -> None:
    root = work_root(symbol)
    root.mkdir(parents=True, exist_ok=True)
    log_path = root / "publisher.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(log_path), logging.StreamHandler(sys.stdout)],
        force=True,
    )


def preflight_live(symbol: str) -> dict:
    sym = assert_mc4_symbol(symbol)
    scope = resolve_multicoin_pd1_scope(sym)
    cfg, client = _client()
    db = cfg.database
    inv = line_inventory(client, db, scope.pipeline_line_id, scope.config_hash)
    last_1m = client.query(
        f"""
        SELECT max(open_time) mx FROM {db}.candles_1m FINAL
        WHERE symbol={{s:String}} AND is_closed=1
        """,
        parameters={"s": sym},
    ).first_item["mx"]
    last_5m = last_closed_5m_decision_close(client, db, sym)
    reader = PublishedActiveReader()
    pub_max = parse_utc(inv["max_decision_close"]) if inv.get("max_decision_close") else None
    if pub_max is None:
        pub_max = reader.max_published_decision_close(
            scope.pipeline_line_id, config_hash=scope.config_hash
        )
    todo = pending_closes_after(pub_max, last_5m) if pub_max else []
    lag = publish_lag_seconds(pub_max, last_5m)
    return {
        "symbol": sym,
        "line": scope.to_dict(),
        "inventory": inv,
        "candles_1m_max": str(last_1m),
        "last_complete_5m_close": last_5m.isoformat(),
        "pending_closes": len(todo),
        "first_pending": todo[0].isoformat() if todo else None,
        "last_pending": todo[-1].isoformat() if todo else None,
        "publish_lag_sec": round(lag, 1) if lag is not None else None,
        "collector": collector_status(sym),
    }


def cmd_status(symbol: str) -> int:
    pf = preflight_live(symbol)
    st = read_state(symbol)
    ck = load_checkpoint(symbol)
    print(json.dumps({"preflight": pf, "worker_state": st, "checkpoint": ck}, indent=2))
    return 0


def _run_catch_up(symbol: str, *, batch_size: int, max_batches: int, dry_run: bool) -> dict:
    sym = assert_mc4_symbol(symbol)
    scope = resolve_multicoin_pd1_scope(sym)
    cfg, client = _client()
    db = cfg.database
    reader = PublishedActiveReader()
    test_run_id = str(uuid.uuid4())
    batches: list[dict] = []
    total_published = 0

    for bi in range(max_batches):
        if _stop:
            break
        last_5m = last_closed_5m_decision_close(client, db, sym)
        published = reader.list_published_closes(scope.pipeline_line_id, config_hash=scope.config_hash)
        todo = pending_closes(published, last_5m)
        if not todo:
            break
        chunk = todo[:batch_size]
        if dry_run:
            batches.append(
                {
                    "dry_run": True,
                    "batch_index": bi,
                    "would_publish": len(chunk),
                    "range": [chunk[0].isoformat(), chunk[-1].isoformat()],
                }
            )
            break
        rep = run_batch(sym, chunk, dry_run=False)
        rep["batch_index"] = bi
        rep["status"] = (
            "BATCH_OK"
            if not rep.get("errors") and not rep.get("stopped_early") and not rep.get("missing_in_batch")
            else "BATCH_FAIL"
        )
        batches.append(rep)
        total_published += int(rep.get("closes_processed") or 0)
        inv = line_inventory(client, db, scope.pipeline_line_id, scope.config_hash)
        save_checkpoint(
            sym,
            {
                "test_run_id": test_run_id,
                "last_batch": bi,
                "last_inventory": inv,
                "last_batch_status": rep["status"],
                "updated_utc": datetime.now(timezone.utc).isoformat(),
            },
        )
        write_state(
            sym,
            {
                "mode": "catch_up",
                "status": "RUNNING" if rep["status"] == "BATCH_OK" else "FAILED",
                "preflight": preflight_live(sym),
                "last_batch": rep,
                "batches_completed": len(batches),
            },
        )
        logging.info(
            "mc4 %s batch %s processed=%s remaining≈%s",
            sym,
            bi,
            rep.get("closes_processed"),
            len(todo) - len(chunk),
        )
        if rep["status"] != "BATCH_OK":
            break

    last_5m = last_closed_5m_decision_close(client, db, sym)
    published = reader.list_published_closes(scope.pipeline_line_id, config_hash=scope.config_hash)
    remaining = pending_closes(published, last_5m)
    inv = line_inventory(client, db, scope.pipeline_line_id, scope.config_hash)
    return {
        "batches": batches,
        "closes_published_this_run": total_published,
        "remaining_pending": len(remaining),
        "final_inventory": inv,
        "caught_up": len(remaining) == 0,
    }


def _run_live_loop(symbol: str, *, poll_sec: float, once: bool, dry_run: bool, batch_size: int) -> dict:
    sym = assert_mc4_symbol(symbol)
    scope = resolve_multicoin_pd1_scope(sym)
    cfg, client = _client()
    db = cfg.database
    reader = PublishedActiveReader()
    test_run_id = str(uuid.uuid4())
    published_closes: list[str] = []
    errors: list[str] = []

    while not _stop:
        last_5m = last_closed_5m_decision_close(client, db, sym)
        inv = line_inventory(client, db, scope.pipeline_line_id, scope.config_hash)
        pub_max = parse_utc(inv["max_decision_close"]) if inv.get("max_decision_close") else None
        if pub_max is None:
            pub_max = reader.max_published_decision_close(
                scope.pipeline_line_id, config_hash=scope.config_hash
            )
        todo = pending_closes_after(pub_max, last_5m) if pub_max else []
        if not todo:
            write_state(
                sym,
                {"mode": "live", "status": "WAITING", "preflight": preflight_live(sym), "poll_sec": poll_sec},
            )
            if once:
                return {"status": "WAITING", "published_this_run": published_closes, "errors": errors}
            time.sleep(poll_sec)
            continue

        if len(todo) > 1 and not dry_run:
            chunk = todo[: max(1, batch_size)]
            rep = run_batch(sym, chunk, dry_run=False)
            ok = (
                "BATCH_OK"
                if not rep.get("errors") and not rep.get("stopped_early") and not rep.get("missing_in_batch")
                else "BATCH_FAIL"
            )
            processed_n = int(rep.get("closes_processed") or 0)
            for dc in chunk[:processed_n]:
                published_closes.append(dc.isoformat())
            inv = line_inventory(client, db, scope.pipeline_line_id, scope.config_hash)
            save_checkpoint(
                sym,
                {
                    "test_run_id": test_run_id,
                    "last_published": chunk[-1].isoformat(),
                    "inventory": inv,
                    "updated_utc": datetime.now(timezone.utc).isoformat(),
                },
            )
            write_state(
                sym,
                {
                    "mode": "live",
                    "status": "RUNNING" if ok == "BATCH_OK" else "FAILED",
                    "preflight": preflight_live(sym),
                    "published_this_session": len(published_closes),
                },
            )
            if rep.get("errors"):
                errors.extend(rep["errors"])
            if ok != "BATCH_OK":
                if once:
                    break
                time.sleep(poll_sec)
                continue
            if once:
                break
            time.sleep(0.5 if len(todo) > len(chunk) else max(1.0, poll_sec))
            continue

        dc = todo[0]
        if not strict_5m_bucket_complete(client, db, sym, dc):
            errors.append(f"{dc.isoformat()}: incomplete 1m bucket")
            time.sleep(poll_sec)
            if once:
                break
            continue

        if dry_run:
            published_closes.append(dc.isoformat())
            if once:
                break
            time.sleep(poll_sec)
            continue

        try:
            row = process_rolling_close(
                symbol=sym,
                timeframe=TIMEFRAME,
                decision_close=dc,
                pool_detail=POOL_DETAIL,
                pipeline_line_id=scope.pipeline_line_id,
                test_run_id=test_run_id,
            )
            published_closes.append(dc.isoformat())
            logging.info("mc4 live %s publish %s fp=%s", sym, dc.isoformat(), row.get("active_state_fingerprint"))
        except Exception as exc:
            errors.append(f"{dc.isoformat()}: {exc!r}")
            logging.exception("mc4 live publish failed %s %s", sym, dc)
            if once:
                break
            time.sleep(poll_sec)
            continue

        inv = line_inventory(client, db, scope.pipeline_line_id, scope.config_hash)
        save_checkpoint(
            sym,
            {
                "test_run_id": test_run_id,
                "last_published": dc.isoformat(),
                "inventory": inv,
                "updated_utc": datetime.now(timezone.utc).isoformat(),
            },
        )
        write_state(
            sym,
            {
                "mode": "live",
                "status": "RUNNING",
                "last_published": dc.isoformat(),
                "preflight": preflight_live(sym),
                "published_this_session": len(published_closes),
            },
        )
        if once:
            break
        time.sleep(0.5 if len(todo) > 1 else max(1.0, poll_sec))

    inv = line_inventory(client, db, scope.pipeline_line_id, scope.config_hash)
    return {
        "status": "STOPPED" if _stop else ("FAILED" if errors else "OK"),
        "published_this_run": published_closes,
        "errors": errors,
        "final_inventory": inv,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="MC4 SOL/BNB 5m PD1 live publisher")
    ap.add_argument("--symbol", required=True, help="SOLUSDT or BNBUSDT")
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--catch-up", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--batch-size", type=int, default=50)
    ap.add_argument("--max-batches", type=int, default=0)
    ap.add_argument("--poll-sec", type=float, default=20.0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    try:
        sym = assert_mc4_symbol(args.symbol)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    if args.out is None:
        args.out = REPO / f"results/mc4_live_publisher_v1/{sym}/last_run_summary.json"

    if args.preflight:
        rep = preflight_live(sym)
        print(json.dumps(rep, indent=2))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rep, indent=2), encoding="utf-8")
        return 0

    if args.status:
        return cmd_status(sym)

    if not args.catch_up and not args.live:
        ap.print_help()
        return 2

    _setup_logging(sym)
    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGINT, _on_stop)

    pf = preflight_live(sym)
    summary: dict = {"symbol": sym, "started_utc": datetime.now(timezone.utc).isoformat(), "preflight_start": pf}

    if args.catch_up or args.live:
        if not args.dry_run:
            acquire_lock(sym)

    if args.catch_up:
        max_b = args.max_batches if args.max_batches > 0 else 10_000
        summary["catch_up"] = _run_catch_up(sym, batch_size=args.batch_size, max_batches=max_b, dry_run=args.dry_run)

    if args.live and not _stop:
        cu = summary.get("catch_up") or {}
        if not args.catch_up or cu.get("caught_up") or args.once:
            summary["live"] = _run_live_loop(
                sym, poll_sec=args.poll_sec, once=args.once, dry_run=args.dry_run, batch_size=args.batch_size
            )
        else:
            summary["live_skipped"] = "catch_up incomplete"

    scope = resolve_multicoin_pd1_scope(sym)
    cfg, client = _client()
    inv = line_inventory(client, db=cfg.database, line_id=scope.pipeline_line_id, cfg_h=scope.config_hash)
    pub_max = parse_utc(inv["max_decision_close"])
    summary["ended_utc"] = datetime.now(timezone.utc).isoformat()
    summary["final_inventory"] = inv
    summary["tail_oracle"] = extended_oracle_check(
        symbol=sym,
        timeframe=TIMEFRAME,
        pool_detail=POOL_DETAIL,
        pipeline_line_id=scope.pipeline_line_id,
        oracle_closes=[pub_max],
    )
    summary["preflight_end"] = preflight_live(sym)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    write_state(sym, {**read_state(sym), "status": "IDLE", "last_run_summary_path": str(args.out)})

    batch_fail = any(b.get("status") != "BATCH_OK" for b in (summary.get("catch_up") or {}).get("batches") or [])
    live_err = (summary.get("live") or {}).get("errors") or []
    if batch_fail or live_err:
        return 5
    if args.catch_up and not (summary.get("catch_up") or {}).get("caught_up", True):
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
