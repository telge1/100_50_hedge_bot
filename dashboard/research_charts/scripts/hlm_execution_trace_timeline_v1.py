#!/usr/bin/env python3
"""Read-only HLM execution-trace timeline. No network. No exchange actions.

Reuses existing JSONL layout from hlm_execution_trace_v1. Does not invent
missing events. Absence from an incomplete local trace does not prove Bybit
never emitted the message.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_DASHBOARD = Path(__file__).resolve().parents[2]
if str(_DASHBOARD) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD))


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(raw.replace("+00:00", "Z"), fmt.replace("%z", "Z")).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def iter_trace_paths(trace_dir: Path, *, symbol: str | None, setup_id: str | None) -> list[Path]:
    paths: list[Path] = []
    if symbol and setup_id:
        from research_charts.hlm_execution_trace_v1 import central_trace_path

        central = central_trace_path(symbol=symbol, live_setup_id=setup_id)
        if central.parent != trace_dir:
            # Honor explicit --trace-dir even if env points elsewhere.
            central = trace_dir / central.name
        paths.append(central)
        paths.extend(sorted(central.parent.glob(f"{central.stem}_*{central.suffix}")))
    unbound = trace_dir / "hlm_e2e_execution_trace.jsonl"
    paths.append(unbound)
    paths.extend(sorted(trace_dir.glob("hlm_e2e_execution_trace_*.jsonl")))
    seen: set[Path] = set()
    out: list[Path] = []
    for p in paths:
        rp = p.resolve() if p.exists() else p
        if rp in seen:
            continue
        seen.add(rp)
        if p.is_file():
            out.append(p)
    return out


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return rows
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            row["_source_file"] = str(path)
            rows.append(row)
    return rows


def _row_ts(row: dict[str, Any]) -> datetime | None:
    return _parse_ts(row.get("ts_utc") or (row.get("payload") or {}).get("ts_utc"))


def matches(
    row: dict[str, Any],
    *,
    symbol: str | None,
    trade_generation: int | None,
    setup_id: str | None,
    order_id: str | None,
    exec_id: str | None,
    correlation_id: str | None,
    ts_from: datetime | None,
    ts_to: datetime | None,
) -> bool:
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    if symbol:
        row_sym = str(row.get("symbol") or payload.get("symbol") or "").upper()
        if row_sym and row_sym != symbol.upper():
            return False
    if setup_id:
        sid = str(row.get("live_setup_id") or payload.get("live_setup_id") or "")
        if sid and sid != setup_id:
            return False
    if trade_generation is not None:
        tg = row.get("trade_generation")
        if tg is None:
            tg = payload.get("trade_generation")
        if tg is not None and int(tg) != int(trade_generation):
            return False
    if order_id:
        oid = str(row.get("order_id") or payload.get("order_id") or "")
        if oid != order_id:
            return False
    if exec_id:
        eid = str(row.get("exec_id") or payload.get("exec_id") or "")
        if eid != exec_id:
            return False
    if correlation_id:
        cid = str(
            row.get("message_correlation_id")
            or row.get("correlation_id")
            or payload.get("message_correlation_id")
            or payload.get("correlation_id")
            or ""
        )
        if cid != correlation_id:
            return False
    ts = _row_ts(row)
    if ts_from and ts and ts < ts_from:
        return False
    if ts_to and ts and ts > ts_to:
        return False
    return True


def summarize(rows: list[dict[str, Any]], *, files: list[Path], coverage_notes: list[str]) -> dict[str, Any]:
    types = Counter(str(r.get("event_type") or "") for r in rows)
    outcomes = Counter(
        str((r.get("payload") or {}).get("reason") or "")
        for r in rows
        if r.get("event_type") == "message_processing_outcome"
    )
    dedupe = [
        r.get("payload") or {}
        for r in rows
        if r.get("event_type") == "exec_dedupe_membership"
    ]
    case_c = [d for d in dedupe if str(d.get("case") or "").startswith("case_c")]
    flats_acct = [r for r in rows if r.get("event_type") == "flat_accounting_lifecycle"]
    heartbeats = [r for r in rows if r.get("event_type") == "ws_heartbeat"]
    timeouts = [r for r in rows if r.get("event_type") == "ws_heartbeat_timeout"]
    idle = [r for r in rows if r.get("event_type") == "ws_idle_recv_timeout"]
    overflows = [r for r in rows if r.get("event_type") == "queue_overflow"]
    readiness = [r for r in rows if r.get("event_type") == "ws_readiness_transition"]
    recovery = [r for r in rows if r.get("event_type") == "accounting_recovery_decision"]
    flats = [r for r in rows if r.get("event_type") == "flat_reconcile_decision"]
    gates = [r for r in rows if r.get("event_type") == "coordinator_write_gate"]
    writes = [r for r in rows if r.get("event_type") == "exchange_write_audit"]
    durations = [
        (r.get("payload") or {})
        for r in rows
        if r.get("event_type") in ("stage_duration", "stage_lock_timing")
    ]
    bottlenecks = sorted(
        [d for d in durations if isinstance(d.get("duration_ms"), (int, float))],
        key=lambda d: float(d.get("duration_ms") or 0),
        reverse=True,
    )[:8]
    dropped = outcomes.get("queue_dropped", 0)
    modes = Counter(str(r.get("trace_mode") or "") for r in rows)
    return {
        "files_read": [str(p) for p in files],
        "event_count": len(rows),
        "trace_modes_seen": dict(modes),
        "event_type_counts": dict(types),
        "connection_coverage": {
            "readiness_transitions": len(readiness),
            "heartbeat_events": len(heartbeats),
            "heartbeat_timeouts": len(timeouts),
            "idle_recv_timeouts": len(idle),
            "subscribe_acks": types.get("ws_subscribe_ack", 0),
            "disconnects": types.get("ws_disconnected", 0),
        },
        "messages": {
            "received_raw": types.get("ws_execution_raw", 0)
            + types.get("ws_order_raw", 0)
            + types.get("ws_position_raw", 0),
            "dequeued": types.get("ws_message_dequeued", 0),
            "processing_outcomes": dict(outcomes),
            "queue_overflows": len(overflows),
            "queue_dropped_outcomes": dropped,
        },
        "authority_transitions": types.get("position_authority_leg", 0) + types.get("order_authority_decision", 0),
        "execution_accounting": {
            "apply_events": types.get("accounting_apply", 0),
            "dedupe_events": len(dedupe),
            "case_c_unresolved": [
                {
                    "exec_id": c.get("exec_id"),
                    "resolved": c.get("resolved"),
                    "result": c.get("result"),
                    "resolver": c.get("resolver"),
                }
                for c in case_c
                if c.get("resolved") is False
            ],
            "case_c_resolved": [
                {
                    "exec_id": c.get("exec_id"),
                    "resolved": c.get("resolved"),
                    "result": c.get("result"),
                    "resolver": c.get("resolver"),
                }
                for c in case_c
                if c.get("resolved") is True
            ],
        },
        "flat_accounting_lifecycle": [
            {
                "phase": (r.get("payload") or {}).get("phase"),
                "trade_generation": (r.get("payload") or {}).get("trade_generation")
                or (r.get("payload") or {}).get("trade_generation_retained"),
                "finalized": (r.get("payload") or {}).get("finalized"),
            }
            for r in flats_acct
        ],
        "rest_recovery_phases": [ (r.get("payload") or {}).get("phase") for r in recovery ],
        "coordinator_blockers": [
            (r.get("payload") or {})
            for r in gates
            if (r.get("payload") or {}).get("authorized") is False
        ],
        "exchange_action_outcomes": [
            {"state": (r.get("payload") or {}).get("state"), "operation": (r.get("payload") or {}).get("operation")}
            for r in writes
        ],
        "flat_reconciliation": [
            {"decision": (r.get("payload") or {}).get("decision"), "reason": (r.get("payload") or {}).get("reason")}
            for r in flats
        ],
        "timing_bottlenecks": bottlenecks,
        "trace_gaps_and_limitations": coverage_notes,
    }


def coverage_limitations(rows: list[dict[str, Any]], files: list[Path]) -> list[str]:
    notes: list[str] = []
    if not files:
        notes.append("No trace files found. Local log cannot observe unwritten events.")
        return notes
    if not rows:
        notes.append("Trace files exist but no matching events after filters.")
    modes = {str(r.get("trace_mode") or "") for r in rows}
    if modes and modes <= {"OFF"}:
        notes.append("Trace mode OFF: absence of events is not evidence of exchange silence.")
    if "FULL" not in modes and rows:
        notes.append(
            f"Trace modes {sorted(modes)} are not FULL; raw private payloads and some DEBUG rows may be missing."
        )
    types = {str(r.get("event_type") or "") for r in rows}
    if "ws_heartbeat" not in types and "ws_readiness_transition" not in types:
        notes.append("No connection/heartbeat coverage in the filtered window.")
    overflow = any(r.get("event_type") == "queue_overflow" for r in rows)
    if overflow:
        notes.append("Queue overflow recorded: dropped inbound frames may invalidate local completeness.")
    dropped_writer = any(
        (r.get("payload") or {}).get("reason") == "queue_dropped" for r in rows
    )
    if dropped_writer:
        notes.append("Trace or trading-queue drops occurred; the writer is not lossless.")
    notes.append(
        "A local timeline can show a message was never observed locally within known coverage. "
        "It cannot prove Bybit never emitted that message."
    )
    return notes


def human_report(summary: dict[str, Any], rows: list[dict[str, Any]], *, limit: int) -> str:
    lines = [
        "HLM execution-trace timeline (read-only)",
        f"events={summary['event_count']} files={len(summary['files_read'])}",
        f"modes={summary['trace_modes_seen']}",
        "",
        "Connection:",
        json.dumps(summary["connection_coverage"], indent=2),
        "",
        "Messages:",
        json.dumps(summary["messages"], indent=2),
        "",
        "Accounting:",
        json.dumps(summary["execution_accounting"], indent=2),
        "",
        "Recovery phases:",
        json.dumps(summary["rest_recovery_phases"], indent=2),
        "",
        "Coordinator denials:",
        json.dumps(summary["coordinator_blockers"], indent=2),
        "",
        "Flat:",
        json.dumps(summary["flat_reconciliation"], indent=2),
        "",
        "Limitations:",
    ]
    for n in summary["trace_gaps_and_limitations"]:
        lines.append(f"- {n}")
    lines.append("")
    lines.append("Timeline:")
    for row in rows[:limit]:
        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        lines.append(
            "  {ts} {etype} {sym} tg={tg} corr={corr} reason={reason}".format(
                ts=row.get("ts_utc"),
                etype=row.get("event_type"),
                sym=row.get("symbol"),
                tg=row.get("trade_generation"),
                corr=row.get("message_correlation_id") or row.get("correlation_id"),
                reason=payload.get("reason") or payload.get("phase") or payload.get("state") or payload.get("decision") or "",
            )
        )
    if len(rows) > limit:
        lines.append(f"  … {len(rows) - limit} more rows omitted")
    return "\n".join(lines) + "\n"


def correlate_optional_files(
    *,
    audit_path: Path | None,
    worker_status_path: Path | None,
    correlation_ids: set[str],
) -> dict[str, Any]:
    extra: dict[str, Any] = {}
    if worker_status_path and worker_status_path.is_file():
        try:
            extra["worker_status"] = json.loads(worker_status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            extra["worker_status_error"] = str(exc)
    if audit_path and audit_path.is_file():
        hits = 0
        try:
            for line in audit_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                if any(cid and cid in line for cid in correlation_ids):
                    hits += 1
        except OSError as exc:
            extra["audit_error"] = str(exc)
        else:
            extra["audit_correlation_hits"] = hits
            extra["audit_note"] = "Counts only; full REAL audit payloads are not copied into this report."
    return extra


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trace-dir", type=Path, default=None, help="Trace directory (default HLM_EXECUTION_TRACE_DIR)")
    p.add_argument("--symbol")
    p.add_argument("--trade-generation", type=int)
    p.add_argument("--setup-id")
    p.add_argument("--order-id")
    p.add_argument("--exec-id")
    p.add_argument("--correlation-id")
    p.add_argument("--from", dest="ts_from")
    p.add_argument("--to", dest="ts_to")
    p.add_argument("--json", action="store_true")
    p.add_argument("--limit", type=int, default=200)
    p.add_argument("--audit", type=Path, help="Optional REAL audit JSONL for id correlation only")
    p.add_argument("--worker-status", type=Path, help="Optional worker status.json")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.trace_dir is None:
        from research_charts.hlm_execution_trace_v1 import resolve_trace_dir

        trace_dir = resolve_trace_dir()
    else:
        trace_dir = args.trace_dir
    files = iter_trace_paths(trace_dir, symbol=args.symbol, setup_id=args.setup_id)
    ts_from = _parse_ts(args.ts_from)
    ts_to = _parse_ts(args.ts_to)
    rows: list[dict[str, Any]] = []
    for path in files:
        for row in load_jsonl(path):
            if matches(
                row,
                symbol=args.symbol,
                trade_generation=args.trade_generation,
                setup_id=args.setup_id,
                order_id=args.order_id,
                exec_id=args.exec_id,
                correlation_id=args.correlation_id,
                ts_from=ts_from,
                ts_to=ts_to,
            ):
                rows.append(row)
    rows.sort(key=lambda r: r.get("ts_utc") or "")
    notes = coverage_limitations(rows, files)
    summary = summarize(rows, files=files, coverage_notes=notes)
    extra = correlate_optional_files(
        audit_path=args.audit,
        worker_status_path=args.worker_status,
        correlation_ids={
            str(r.get("message_correlation_id") or r.get("correlation_id") or "")
            for r in rows
            if r.get("message_correlation_id") or r.get("correlation_id")
        },
    )
    if extra:
        summary["optional_correlation"] = extra
    if args.json:
        print(json.dumps({"summary": summary, "events": rows[: args.limit]}, indent=2, default=str))
    else:
        sys.stdout.write(human_report(summary, rows, limit=args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
