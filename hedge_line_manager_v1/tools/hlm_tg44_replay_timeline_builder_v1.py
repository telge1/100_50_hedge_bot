#!/usr/bin/env python3
"""Build TG44 unified replay timeline from committed JSON evidence (no production reads)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_MILESTONE_META: list[tuple[str, str, str]] = [
    ("M01", "START", "2026-12-22T11:13:00.399Z"),
    ("M02", "ENTRY_FILL", "2026-12-22T11:13:04.767Z"),
    ("M03", "HEDGE_ORDER", "2026-12-22T11:13:09.969Z"),
    ("M04", "INITIAL_TP", "2026-12-22T11:13:22.403Z"),
    ("M05", "HEDGE_FILL", "2026-12-22T11:13:58.244Z"),
    ("M06", "DYNAMIC_BE", "2026-12-22T11:14:17.018Z"),
    ("M07", "PARTIAL_AMEND", "2026-12-22T11:15:43.024Z"),
    ("M08", "AMEND_FILL_RACE", "2026-12-22T11:16:05.675Z"),
    ("M09", "PARTIAL_FILL_RETIREMENT", "2026-12-22T11:16:23.730Z"),
    ("M10", "CLOSE_REST", "2026-12-22T11:16:22.887Z"),
    ("M11", "BE_RECENTER", "2026-12-22T11:16:25.728Z"),
    ("M12", "TERMINAL_FILLS", "2026-12-22T11:18:45.373Z"),
    ("M13", "FLAT", "2026-12-22T11:19:02.888Z"),
    ("M14", "ACCOUNTING_RETIREMENT", "2026-12-22T11:19:04.000Z"),
]


def _execution_to_ws_rows(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    ws_row = {
        "symbol": str(row.get("symbol") or "DOGEUSDT").upper(),
        "execId": str(row.get("execId") or row.get("exec_id") or ""),
        "orderId": str(row.get("orderId") or row.get("order_id") or ""),
        "orderLinkId": str(row.get("orderLinkId") or row.get("order_link_id") or ""),
        "side": str(row.get("side") or ""),
        "execQty": str(row.get("execQty") or row.get("exec_qty") or ""),
        "execPrice": str(row.get("execPrice") or row.get("exec_price") or ""),
        "execType": str(row.get("execType") or "Trade"),
        "execTime": str(row.get("execTime") or row.get("exec_time") or ""),
    }
    fast = {"topic": "execution.fast.linear", "data": [dict(ws_row)]}
    full = {"topic": "execution.linear", "data": [dict(ws_row)]}
    return fast, full


def build_unified_timeline(
    *,
    p0_evidence: Path,
    terminal_evidence: Path,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    def _add(ts: str, typ: str, payload: dict[str, Any], *, source: str) -> None:
        events.append({"ts_utc": ts, "type": typ, "source": source, "payload": payload})

    _add("2026-12-22T11:13:00.399Z", "live_start", {"correlation_id": "hlm-start:DOGEUSDT:mxylukcw:5kazh8"}, source="master_audit")

    ws_msgs = json.loads((p0_evidence / "tg44_ws_replay_messages.json").read_text(encoding="utf-8"))
    for item in ws_msgs:
        _add(
            str(item["ts_utc"]),
            "ws_ingress",
            {"fast": item["fast"], "full": item["full"], "source_event_id": item.get("source_event_id")},
            source="tg44_ws_replay_messages",
        )

    terminal = json.loads(terminal_evidence.read_text(encoding="utf-8"))
    for ex in terminal.get("executions") or []:
        fast, full = _execution_to_ws_rows(ex)
        ts_ms = int(ex.get("execTime") or 0)
        # ISO approx for ordering among terminal batch
        ts = "2026-12-22T11:18:45.373Z"
        _add(
            ts,
            "ws_ingress",
            {
                "fast": fast,
                "full": full,
                "terminal_query_label": ex.get("query_label"),
                "duplicate_exec_id_pair": ex.get("execId") == "58e3628f-13f1-4e04-9ac5-543b2d3f4319",
            },
            source="TG44_TERMINAL_EXECUTION_EXCHANGE_EVIDENCE",
        )

    order_events = json.loads((p0_evidence / "tg44_order_lifecycle_events.json").read_text(encoding="utf-8"))
    for row in order_events:
        et = str(row.get("event_type") or "")
        if et in ("order_amend_confirm_failed", "order_cancel_terminal_confirmed", "order_create_confirmed"):
            _add(str(row.get("ts_utc")), "trace_order_event", {"event_type": et, "payload": row.get("payload")}, source="trace")

    for mid, label, ts in _MILESTONE_META:
        _add(ts, "milestone", {"milestone_id": mid, "label": label}, source="phase2_schedule")

    # Worker ticks after major ingress (productive path cadence; not historical latency)
    tick_ts = [
        "2026-12-22T11:13:05.000Z",
        "2026-12-22T11:13:10.000Z",
        "2026-12-22T11:13:23.000Z",
        "2026-12-22T11:14:00.000Z",
        "2026-12-22T11:14:18.000Z",
        "2026-12-22T11:16:06.000Z",
        "2026-12-22T11:16:24.000Z",
        "2026-12-22T11:18:46.000Z",
        "2026-12-22T11:19:03.000Z",
    ]
    for ts in tick_ts:
        _add(ts, "worker_tick", {}, source="phase2_schedule")

    _TYPE_ORDER = {
        "live_start": 0,
        "ws_ingress": 10,
        "trace_order_event": 20,
        "worker_tick": 30,
        "milestone": 90,
    }

    events.sort(key=lambda e: (e["ts_utc"], _TYPE_ORDER.get(e["type"], 50)))
    return events


def write_timeline(path: Path, timeline: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(timeline, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--p0-evidence", type=Path, required=True)
    ap.add_argument("--terminal-evidence", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    tl = build_unified_timeline(p0_evidence=args.p0_evidence, terminal_evidence=args.terminal_evidence)
    write_timeline(args.out, tl)
    print(json.dumps({"ok": True, "events": len(tl)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())