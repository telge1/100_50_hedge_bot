#!/usr/bin/env python3
"""COLS V1 browser baseline harness — isolated fake exchange, metrics archive path only."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

_DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _DASHBOARD_ROOT.parent
for p in (_REPO_ROOT, _DASHBOARD_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from hlm_p1hegb_browser_e2e_harness_v1 import _configure_env, _install_fake_exchange  # noqa: E402


def _write_baseline_report(out: Path, *, notes: list[str]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": "hlm_cols_v1_browser_baseline_v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cdp_performance_trace": "NOT_RUN",
        "assign_first_click_matrix": "NOT_RUN",
        "notes": notes,
        "next": [
            "Playwright/CDP: draw→immediate assign×20",
            "Performance trace: long tasks + overlay refresh metrics",
        ],
    }
    out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="COLS V1 isolated browser baseline (API harness + report stub)")
    parser.add_argument("--root", type=Path, required=True, help="temp isolation root")
    parser.add_argument("--report", type=Path, default=None, help="baseline JSON output")
    args = parser.parse_args()
    os.environ.setdefault("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    _configure_env(args.root)
    _install_fake_exchange()
    notes = [
        "Fake exchange API harness reused from P1HE-GB; full CDP browser matrix not executed in this runner.",
        "Use COLS cache buster hlm-cols-v1-chart-order-lines-v1 when driving real browser against this server.",
    ]
    report = args.report or (
        _REPO_ROOT / "hedge_line_manager_v1/reports/cols_v1_browser_baseline_pre_implementation.json"
    )
    _write_baseline_report(report, notes=notes)
    print(json.dumps({"ok": True, "report": str(report)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())