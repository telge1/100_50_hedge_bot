#!/usr/bin/env python3
"""TG44 trace-anchored replay — Phase 0 evidence freeze (read-only source harvest).

Reads production log paths once; writes structured fixtures under --out-dir.
Does not mutate source files. Masking is for future Git export only (correlations preserved).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_TG = 44
_PRIMARY_CUTOFF = "2026-12-22T11:22:30Z"
_REARM_START = "2026-12-22T11:09:25Z"
_TG44_FIRST = "2026-12-22T11:12:59Z"

_EVENT_TYPES_STRUCT = frozenset(
    {
        "ws_execution_parsed",
        "ws_message_dequeued",
        "accounting_apply",
        "order_amend_confirmed",
        "order_amend_confirm_failed",
        "order_create_confirmed",
        "order_cancel_terminal_confirmed",
        "exit_coord_partial_tp_fill",
        "pending_intent_transition",
        "flat_confirmed",
        "flat_accounting_lifecycle",
        "post_fill_rest_reconcile_result",
        "post_fill_rest_reconcile_started",
        "rest_ledger_qty_mismatch",
        "exec_dedupe_membership",
        "bybit_response",
        "bybit_request",
        "bybit_transport",
        "reconcile_positions_outcome",
        "stage_lock_timing",
        "ws_ingestion_wake_lock_busy",
        "real_be_exit_plan",
        "real_be_exit_sync_applied",
        "overlay_delivery",
        "chart_projection",
    }
)


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip().replace("+00:00", "Z")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _mask_text(text: str) -> str:
    text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "«IP-MASKED»", text)
    text = re.sub(r"(?i)(api[_-]?key|secret|token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{8,}", r"\1=«REDACTED»", text)
    return text


def _mask_obj(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _mask_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask_obj(v) for v in obj]
    if isinstance(obj, str):
        return _mask_text(obj)
    return obj


def _is_tg44_row(row: dict[str, Any]) -> bool:
    if int(row.get("trade_generation") or 0) == _TG:
        return True
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    if int(payload.get("trade_generation") or 0) == _TG:
        return True
    return False


def iter_trace_rows(trace_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not trace_path.is_file():
        return rows
    for line in trace_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and _is_tg44_row(row):
            rows.append(row)
    rows.sort(key=lambda r: (_parse_ts(r.get("ts_utc")) or datetime.min.replace(tzinfo=timezone.utc)))
    return rows


def _write_json(path: Path, doc: Any, *, mask: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = _mask_obj(doc) if mask else doc
    path.write_text(json.dumps(out, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]], *, mask: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            out = _mask_obj(row) if mask else row
            f.write(json.dumps(out, default=str) + "\n")


def build_ws_execution_sequence(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """First-seen ordered ws_execution_parsed rows (exchange ingress evidence)."""
    seen: set[tuple[str, str, str, str]] = set()
    sequence: list[dict[str, Any]] = []
    gaps: list[dict[str, str]] = []
    exec_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("event_type") != "ws_execution_parsed":
            continue
        pl = dict(row.get("payload") or {})
        eid = str(pl.get("exec_id") or "")
        oid = str(pl.get("order_id") or "")
        side = str(pl.get("side") or "")
        key = (eid, oid, side, str(pl.get("exec_qty") or ""))
        exec_groups[eid].append(pl)
        if key in seen:
            continue
        seen.add(key)
        sequence.append(
            {
                "ts_utc": row.get("ts_utc"),
                "event_id": row.get("event_id"),
                "payload": pl,
            }
        )
    for eid, group in exec_groups.items():
        order_ids = {str(g.get("order_id") or "") for g in group}
        sides = {str(g.get("side") or "") for g in group}
        links = {str(g.get("order_link_id") or "") for g in group}
        if len(order_ids) > 1 or len(sides) > 1:
            gaps.append(
                {
                    "kind": "UNVERIFIED_DUPLICATE_EXEC_ID_CONFLICT",
                    "exec_id": eid,
                    "order_ids": ",".join(sorted(order_ids)),
                    "sides": ",".join(sorted(sides)),
                    "order_links": ",".join(sorted(links)),
                    "note": "Same exec_id with differing order_id/side in ws_execution_parsed — ownership UNVERIFIED",
                }
            )
        if eid and not any(str(g.get("order_link_id") or "").strip() for g in group):
            gaps.append(
                {
                    "kind": "EVIDENCE_GAP_MISSING_ORDER_LINK",
                    "exec_id": eid,
                    "order_ids": ",".join(sorted(order_ids)),
                    "note": "Empty order_link_id on execution ingress",
                }
            )
    return sequence, gaps


def ws_messages_from_parsed_payload(pl: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    row: dict[str, Any] = {
        "symbol": str(pl.get("symbol") or _SYM).upper(),
        "execId": str(pl.get("exec_id") or ""),
        "orderId": str(pl.get("order_id") or ""),
        "orderLinkId": str(pl.get("order_link_id") or ""),
        "side": str(pl.get("side") or ""),
        "execQty": str(pl.get("exec_qty") or ""),
        "execPrice": str(pl.get("exec_price") or ""),
        "execType": str(pl.get("exec_type") or "Trade"),
        "execTime": str(pl.get("exec_time") or ""),
    }
    if pl.get("positionIdx") is not None:
        row["positionIdx"] = pl.get("positionIdx")
    if pl.get("fee") is not None:
        row["execFee"] = str(pl.get("fee"))
    if pl.get("fee_currency"):
        row["feeCurrency"] = pl.get("fee_currency")
    fast = {"topic": "execution.fast.linear", "data": [dict(row)]}
    full = {"topic": "execution.linear", "data": [dict(row)]}
    return fast, full


def freeze(source_root: Path, out_dir: Path, *, baseline_sha: str, git_sha: str) -> dict[str, Any]:
    ud = source_root / "dashboard/research_charts/user_data"
    trace_path = ud / "hlm_execution_trace_v1" / f"{_SYM}_{_LIVE}_e2e_execution_trace.jsonl"
    ledger_path = ud / "hlm_worker" / f"ledger_{_BASE}.json"
    session_path = ud / "hlm_live_real_exec_v1" / f"{_SYM}_{_LIVE}_real_exec.json"
    preview_path = ud / "hlm_live_preview_v1" / f"{_SYM}_{_LIVE}_preview.json"
    audit_path = ud / "hlm_live_real_audit_v1" / f"{_SYM}_{_LIVE}_real_audit.jsonl"
    pre_flat_backup = (
        ud
        / "hlm_live_real_exec_v1/backups"
        / f"pre_flat_position_reconcile_{_SYM}_{_LIVE}_real_exec.json.20261222T111902Z"
    )

    evidence = out_dir / "evidence"
    raw_mirror = evidence / "source_sha256"
    raw_mirror.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, Any] = {
        "assignment": "HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_0_1",
        "baseline_functional_sha": baseline_sha,
        "git_head_docs": git_sha,
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "hedge_setup_id": _BASE,
        "trade_generation": _TG,
        "windows": {
            "rearm_start_utc": _REARM_START,
            "tg44_first_trace_utc": _TG44_FIRST,
            "primary_audit_cutoff_utc": _PRIMARY_CUTOFF,
            "post_cutoff_supplement": True,
        },
        "sources": {},
        "artifacts": {},
        "evidence_gaps": [],
        "unverified": [],
        "performance_reference_live_only": {},
    }

    sources = [
        ("execution_trace", trace_path),
        ("worker_ledger", ledger_path),
        ("real_session", session_path),
        ("live_preview", preview_path),
        ("real_audit", audit_path),
        ("session_pre_flat_milestone", pre_flat_backup),
    ]
    for label, path in sources:
        rec: dict[str, Any] = {"path": str(path), "exists": path.is_file()}
        if path.is_file():
            rec["bytes"] = path.stat().st_size
            rec["sha256"] = _sha256_file(path)
            sidecar = raw_mirror / f"{label}.sha256"
            sidecar.write_text(f"{rec['sha256']}  {path.name}\n", encoding="utf-8")
        else:
            manifest["evidence_gaps"].append(f"missing_source:{label}:{path}")
        manifest["sources"][label] = rec

    tg44_rows = iter_trace_rows(trace_path)
    if not tg44_rows:
        manifest["evidence_gaps"].append("no_tg44_trace_rows")
    last_ts = tg44_rows[-1].get("ts_utc") if tg44_rows else None
    manifest["windows"]["tg44_last_trace_utc"] = last_ts

    _write_jsonl(evidence / "tg44_execution_trace_full.jsonl", tg44_rows)
    manifest["artifacts"]["tg44_execution_trace_full.jsonl"] = {
        "count": len(tg44_rows),
        "sha256": _sha256_file(evidence / "tg44_execution_trace_full.jsonl"),
    }

    primary_rows = [r for r in tg44_rows if (r.get("ts_utc") or "") <= _PRIMARY_CUTOFF]
    supplement_rows = [r for r in tg44_rows if (r.get("ts_utc") or "") > _PRIMARY_CUTOFF]
    _write_jsonl(evidence / "tg44_execution_trace_primary_cutoff.jsonl", primary_rows)
    _write_jsonl(evidence / "tg44_execution_trace_post_cutoff_supplement.jsonl", supplement_rows)
    manifest["artifacts"]["trace_primary_count"] = len(primary_rows)
    manifest["artifacts"]["trace_supplement_count"] = len(supplement_rows)

    structured = [r for r in tg44_rows if r.get("event_type") in _EVENT_TYPES_STRUCT]
    _write_jsonl(evidence / "tg44_structured_events.jsonl", structured)
    type_counts = Counter(r.get("event_type") for r in tg44_rows)
    _write_json(evidence / "tg44_event_type_counts.json", dict(type_counts.most_common()))

    ws_seq, ws_gaps = build_ws_execution_sequence(tg44_rows)
    _write_json(evidence / "tg44_ws_execution_ingress_sequence.json", ws_seq)
    manifest["artifacts"]["ws_execution_ingress_unique_rows"] = len(ws_seq)
    manifest["unverified"].extend(ws_gaps)

    ws_replay_messages = []
    for item in ws_seq:
        fast, full = ws_messages_from_parsed_payload(item["payload"])
        ws_replay_messages.append(
            {"ts_utc": item["ts_utc"], "fast": fast, "full": full, "source_event_id": item.get("event_id")}
        )
    _write_json(evidence / "tg44_ws_replay_messages.json", ws_replay_messages)

    accounting_apply = [r for r in tg44_rows if r.get("event_type") == "accounting_apply"]
    _write_json(evidence / "tg44_accounting_apply_oracle.json", accounting_apply)

    order_events = [
        r
        for r in tg44_rows
        if r.get("event_type")
        in (
            "order_amend_confirmed",
            "order_amend_confirm_failed",
            "order_create_confirmed",
            "order_cancel_terminal_confirmed",
        )
    ]
    _write_json(evidence / "tg44_order_lifecycle_events.json", order_events)

    dedupe_rows = [r for r in tg44_rows if r.get("event_type") == "exec_dedupe_membership"]
    _write_jsonl(evidence / "tg44_exec_dedupe_membership.jsonl", dedupe_rows)

    pending = [r for r in tg44_rows if r.get("event_type") == "pending_intent_transition"]
    _write_json(evidence / "tg44_pending_intent_transitions.json", pending)

    flat_lifecycle = [r for r in tg44_rows if r.get("event_type") == "flat_accounting_lifecycle"]
    _write_jsonl(evidence / "tg44_flat_accounting_lifecycle.jsonl", flat_lifecycle)

    lock_rows = [r for r in tg44_rows if r.get("event_type") == "stage_lock_timing"]
    holds = []
    for r in lock_rows:
        pl = r.get("payload") or {}
        ms = pl.get("hold_ms") or pl.get("hold_duration_ms")
        if ms is not None:
            holds.append(float(ms))
    queue_waits = []
    for r in tg44_rows:
        if r.get("event_type") != "ws_message_dequeued":
            continue
        pl = r.get("payload") or {}
        qw = pl.get("queue_wait_ms")
        if qw is not None:
            queue_waits.append(float(qw))
    manifest["performance_reference_live_only"] = {
        "note": "Historical production measurements — not replay performance",
        "stage_lock_hold_ms_count": len(holds),
        "stage_lock_hold_ms_max": max(holds) if holds else None,
        "ws_message_dequeued_queue_wait_ms_top3": sorted(queue_waits, reverse=True)[:3],
        "ws_ingestion_wake_lock_busy_count": type_counts.get("ws_ingestion_wake_lock_busy", 0),
        "documented_audit_spikes_ms": [22330.86, 17871.7, 15762.6, 36010.4],
    }

    # Static copies (milestones)
    if ledger_path.is_file():
        shutil.copy2(ledger_path, evidence / "milestone_worker_ledger_observed.json")
    if pre_flat_backup.is_file():
        shutil.copy2(pre_flat_backup, evidence / "milestone_session_pre_flat_20261222T111902Z.json")
    if session_path.is_file():
        shutil.copy2(session_path, evidence / "milestone_session_terminal_disk.json")

    if preview_path.is_file():
        preview_doc = json.loads(preview_path.read_text(encoding="utf-8"))
        slim = {
            k: preview_doc.get(k)
            for k in (
                "symbol",
                "live_setup_id",
                "revision",
                "trade_generation",
                "strategy",
                "action_lines",
                "sync_state",
                "primary_side",
            )
        }
        _write_json(evidence / "milestone_preview_slim.json", slim)

    # Real audit window filter (timestamp in JSON body)
    audit_rows: list[dict[str, Any]] = []
    if audit_path.is_file():
        for line in audit_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if _LIVE not in line and str(_TG) not in line:
                continue
            try:
                doc = json.loads(line)
            except json.JSONDecodeError:
                continue
            ts = doc.get("ts_utc") or doc.get("timestamp_utc") or doc.get("ts")
            if ts and str(ts) >= _TG44_FIRST:
                audit_rows.append(doc)
        _write_jsonl(evidence / "tg44_real_audit_from_first_trace.jsonl", audit_rows, mask=True)
        manifest["artifacts"]["real_audit_rows_from_tg44_start"] = len(audit_rows)

    known_gaps = [
        "partial_order_create_confirmed missing in execution trace (audit S028)",
        "entry_exec_price_qty not in trace short extract — see real_audit if present",
        "terminal_execution ownership for exec_id 58e3628f-* UNVERIFIED (duplicate order_id rows)",
    ]
    manifest["evidence_gaps"].extend(known_gaps)

    ist = {
        "ledger_fill_count": 3,
        "ledger_fill_actions": ["MAIN_LONG_OPEN", "HEDGE_OPEN_50", "HEDGE_CLOSE_25"],
        "ledger_residual_at_flat_preflat": {"long_qty": "500", "short_qty": "125"},
        "terminal_ws_executions_present_in_trace": True,
        "terminal_fills_booked_in_ledger": False,
        "partial_tp_lifecycle_tp_filled": True,
        "partial_overlay_retirement_live": False,
        "order_amend_confirm_failed_partial": True,
        "accounting_recovery_pending_post_flat": True,
        "dynamic_be_exit_sync_pending_intent": True,
        "status_display_ok_while_recovery_pending": "BROWSER_PHASE4",
    }
    soll = {
        "ledger_includes_all_owned_terminal_fills": True,
        "ledger_flat_residual": {"long_qty": "0", "short_qty": "0"},
        "partial_tp_drawing_retired_after_fill": True,
        "be_projection_matches_exchange_confirmed_center": True,
        "no_accounting_recovery_pending_after_flat": True,
        "pending_intent_finalized": True,
        "amend_confirm_failed_absent_unless_exchange_reject": True,
    }
    _write_json(evidence / "oracle_ist_observed_e6848ed0.json", ist)
    _write_json(evidence / "oracle_soll_regression_contract.json", soll)

    _write_json(evidence / "EVIDENCE_MANIFEST.json", manifest)
    _write_json(out_dir / "EVIDENCE_MANIFEST.json", manifest)

    # Masked export for future git
    _write_json(evidence / "export_masked/EVIDENCE_MANIFEST.masked.json", manifest, mask=True)

    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description="TG44 Phase 0 evidence freeze")
    ap.add_argument("--source-root", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--baseline-sha", default="e6848ed0f75c83f2facbb52f82b38e4c22b80bb2")
    ap.add_argument("--git-sha", default="167b37c1920caaa5c37a4bfc4f8de23ff3ec20a8")
    args = ap.parse_args()
    manifest = freeze(args.source_root.resolve(), args.out_dir.resolve(), baseline_sha=args.baseline_sha, git_sha=args.git_sha)
    print(json.dumps({"ok": True, "artifact_count": len(manifest.get("artifacts", {})), "tg44_trace_rows": manifest["artifacts"].get("tg44_execution_trace_full.jsonl", {}).get("count")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())