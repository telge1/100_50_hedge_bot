#!/usr/bin/env python3
"""Config and clock parity checks. Read-only: never calls process_rolling_close."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools" / "mc7f_zec_qnt_live_publisher_v1"), str(REPO)]

import publisher  # noqa: E402
from research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_runner import (  # noqa: E402
    process_rolling_close,
)
from research_charts.mc7a_zec_qnt_scope_v1 import (  # noqa: E402
    MC7A_QNT_FULL_LINE,
    MC7A_ZEC_FULL_LINE,
    assert_mc7a_write_target,
)
from research_charts.multicoin_pd1_scope_v1 import PD1_CONFIG_HASH_5M  # noqa: E402

EXPECTED = {
    "ZECUSDT": MC7A_ZEC_FULL_LINE,
    "QNTUSDT": MC7A_QNT_FULL_LINE,
}
SEAL = datetime(2026, 11, 19, 8, 0, tzinfo=timezone.utc)


def main() -> int:
    assert publisher.historical_lock_path("ZECUSDT") == (
        REPO / "results/mc7a_zec_qnt_full_worker_v1/ZECUSDT/worker.lock"
    )
    assert publisher.historical_lock_path("QNTUSDT") == (
        REPO / "results/mc7a_zec_qnt_full_worker_v1/QNTUSDT/worker.lock"
    )
    try:
        assert_mc7a_write_target("ZECUSDT", "historical_mixed_frozen_doge_apr_sep_2026_v1_5mpd1_v1")
    except PermissionError:
        pass
    else:
        raise SystemExit("protected DOGE line was not refused")
    reports = {}
    for sym, line in EXPECTED.items():
        report = publisher.status_report(sym)
        reports[sym] = report
        if report["pipeline_line_id"] != line:
            raise SystemExit(f"{sym} line mismatch {report['pipeline_line_id']}")
        if report["config_hash"] != PD1_CONFIG_HASH_5M:
            raise SystemExit(f"{sym} hash mismatch")
        pub = datetime.fromisoformat(report["publish_max"])
        if pub != SEAL:
            raise SystemExit(f"{sym} publish_max {pub} is not the historical seal")
        nxt = datetime.fromisoformat(report["next_close"])
        if nxt != SEAL + timedelta(minutes=5):
            raise SystemExit(f"{sym} next close {nxt} is not seal+5m")
        if report["pending_closes"] < 1:
            raise SystemExit(f"{sym} has no pending closes")
        if report["armed"]:
            raise SystemExit("status path is armed")
    if process_rolling_close.__module__ != (
        "research_charts.live_micro_lld_v2_ch_test.active_snapshot.rolling_runner"
    ):
        raise SystemExit("process_rolling_close is not the canonical runner")
    print(json.dumps({"status": "CONFIG_PARITY_PASS", "reports": reports}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
