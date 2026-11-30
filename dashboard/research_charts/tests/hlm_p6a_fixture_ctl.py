#!/usr/bin/env python3
"""CLI for dev ledger fixture (isolated tests only). Not an HTTP API."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _bootstrap() -> None:
    dash = Path(__file__).resolve().parents[2]
    os.environ.setdefault("HLM_DEV_MODE", "1")
    os.environ.setdefault(
        "HLM_DEV_USER_DATA_DIR",
        str(dash / "research_charts" / "user_data_hlm_rebuild"),
    )
    os.environ.setdefault("HLM_DEV_POOLS_ROOT", "/home/telgenbuescher/projects/orders_hlm_dev")
    sys.path.insert(0, str(dash))
    sys.path.insert(0, "/home/telgenbuescher/projects/orders_hlm_dev")


def main() -> int:
    _bootstrap()
    from research_charts.hlm_dev_ledger_fixture_v1 import (
        clear_dev_ledger_fixture,
        write_dev_ledger_fixture,
    )
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("set-ledger")
    w.add_argument("--symbol", default="DOGEUSDT")
    w.add_argument("--fixture", choices=["ref_a", "cycle_b"], default="ref_a")
    w.add_argument("--step", type=int, default=0)
    c = sub.add_parser("clear-ledger")
    r = sub.add_parser("reset-exit-state")
    r.add_argument("--setup-id", required=True)
    r.add_argument("--symbol", default="DOGEUSDT")
    args = ap.parse_args()
    if args.cmd == "set-ledger":
        write_dev_ledger_fixture(
            symbol=args.symbol,
            fixture=args.fixture,
            step=args.step if args.fixture == "cycle_b" else None,
        )
        print("ok", args.fixture, args.step)
        return 0
    if args.cmd == "clear-ledger":
        clear_dev_ledger_fixture()
        print("cleared")
        return 0
    if args.cmd == "reset-exit-state":
        import json

        from research_charts.hlm_exit_state_v1 import _load_all, _save_all

        data = _load_all()
        data.pop(str(args.setup_id).strip(), None)
        _save_all(data)
        print("reset", args.setup_id)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())