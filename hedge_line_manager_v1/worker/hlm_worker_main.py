#!/usr/bin/env python3
"""HLM-D isolated worker (read-only WS + accounting). No order writes."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DASH = ROOT / "dashboard"
sys.path.insert(0, str(DASH))

os.environ.setdefault("HLM_DEV_MODE", "1")
os.environ.setdefault(
    "HLM_DEV_POOLS_ROOT",
    os.environ.get("HLM_DEV_POOLS_ROOT", "/home/telgenbuescher/projects/pools+ob+delta_bot"),
)


def main() -> int:
    parser = argparse.ArgumentParser(description="HLM worker — private WS read-only")
    parser.add_argument("--probe-seconds", type=float, default=0, help="Exit after N seconds (WS probe)")
    parser.add_argument("--reconcile-symbol", default="", help="REST position reconcile once")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
    from research_charts.hlm_worker_runtime_v1 import worker_singleton_lock
    from research_charts.hlm_worker_ws_v1 import HlmWorkerWsClient

    engine = HlmWorkerEngine()

    def on_msg(msg: dict) -> None:
        engine.ingest_ws_message(msg)

    client = HlmWorkerWsClient(on_msg)
    probe = args.probe_seconds or float(os.environ.get("HLM_WORKER_PROBE_SECONDS", "0") or 0)

    if args.reconcile_symbol.strip():
        from research_charts.hlm_bybit_readonly_v1 import assert_private_read_allowed

        os.environ.setdefault("HLM_PRIVATE_READ_ENABLED", "1")
        assert_private_read_allowed()
        print(engine.reconcile_rest_positions(args.reconcile_symbol.strip()))
        return 0

    stop = False

    def _stop(*_a) -> None:
        nonlocal stop
        stop = True
        client.running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    with worker_singleton_lock():
        try:
            asyncio.run(client.run(probe_seconds=probe if probe > 0 else None))
        except RuntimeError as exc:
            if "already running" in str(exc):
                print(str(exc), file=sys.stderr)
                return 3
            raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())