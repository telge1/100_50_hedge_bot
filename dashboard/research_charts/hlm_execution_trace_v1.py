"""HLM end-to-end execution trace (async JSONL, HLM_EXECUTION_TRACE_MODE)."""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

MODE_OFF = "OFF"
MODE_STANDARD = "STANDARD"
MODE_NORMAL = "NORMAL"
MODE_DEBUG = "DEBUG"
MODE_FULL = "FULL"
_MODE_ALIASES = {MODE_NORMAL: MODE_NORMAL}  # NORMAL is STANDARD-compatible; kept distinct for JSONL.

_STAGE_ORDER = (
    "chart",
    "frontend_api",
    "backend_http",
    "validation",
    "live_preview",
    "strategy",
    "order_plan",
    "order_engine",
    "bybit_rest",
    "bybit_rest_normalized",
    "bybit_ws_raw",
    "ws_parser",
    "worker",
    "session_persist",
    "chart_feedback",
)

_REDACT_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "api-key",
        "secret",
        "sign",
        "signature",
        "x-bapi-sign",
        "x-bapi-api-key",
        "authorization",
        "token",
        "password",
        "passphrase",
    }
)

_STANDARD_EVENT_TYPES = frozenset(
    {
        "operator_action",
        "api_request",
        "api_response",
        "order_plan",
        "bybit_request",
        "bybit_response",
        "bybit_transport",
        "bybit_method_return",
        "fetch_positions_return",
        "reconcile_positions_outcome",
        "positions_rest_chain",
        "ws_execution_raw",
        "ws_execution_parsed",
        "ws_entry_match",
        "ws_merge_status",
        "ws_ownership_verdict",
        "accounting_apply",
        "accounting_ledger_snapshot",
        "worker_position_probe",
        "cancel_path",
        "worker_tick",
        "worker_tick_outcome",
        "session_saved",
        "position_authority_decision",
        "hedge_cancel_authorization",
        "validation_result",
        "drag_release",
        "drag_payload_sent",
    }
)


@dataclass
class TraceContext:
    trace_id: str = ""
    parent_event_id: str | None = None
    symbol: str = ""
    live_setup_id: str = ""
    trade_generation: int | None = None
    correlation_id: str | None = None
    action_id: str | None = None
    message_correlation_id: str | None = None
    exchange_message_id: str | None = None
    data_row_index: int | None = None
    connection_epoch: int | None = None
    connection_instance_id: str | None = None
    worker_tick_id: str | None = None
    request_id: str | None = None
    lifecycle_transition_id: str | None = None
    account_environment: str | None = None
    category: str | None = None
    topic: str | None = None
    setup_id: str | None = None
    order_link_generation: int | None = None
    physical_position_idx: int | None = None
    strategy_role: str | None = None
    order_id: str | None = None
    order_link_id: str | None = None
    exec_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id or None,
            "parent_event_id": self.parent_event_id,
            "symbol": self.symbol or None,
            "live_setup_id": self.live_setup_id or None,
            "trade_generation": self.trade_generation,
            "correlation_id": self.correlation_id,
            "action_id": self.action_id,
            "message_correlation_id": self.message_correlation_id,
            "exchange_message_id": self.exchange_message_id,
            "data_row_index": self.data_row_index,
            "connection_epoch": self.connection_epoch,
            "connection_instance_id": self.connection_instance_id,
            "worker_tick_id": self.worker_tick_id,
            "request_id": self.request_id,
            "lifecycle_transition_id": self.lifecycle_transition_id,
            "account_environment": self.account_environment,
            "category": self.category,
            "topic": self.topic,
            "setup_id": self.setup_id,
            "order_link_generation": self.order_link_generation,
            "physical_position_idx": self.physical_position_idx,
            "strategy_role": self.strategy_role,
            "order_id": self.order_id,
            "order_link_id": self.order_link_id,
            "exec_id": self.exec_id,
        }


_ctx: ContextVar[TraceContext | None] = ContextVar("hlm_execution_trace_ctx", default=None)

_QUEUE: queue.SimpleQueue[dict[str, Any] | None] = queue.SimpleQueue()
_WRITER_STARTED = False
_WRITER_LOCK = threading.Lock()
_METRICS = {
    "enqueued": 0,
    "written": 0,
    "dropped_queue_full": 0,
    "dropped_critical": 0,
    "dropped_mode_off": 0,
    "writer_errors": 0,
    "rotation_errors": 0,
    "queue_high_water": 0,
    "last_flush_mono": 0.0,
}
_MAX_QUEUE = int(os.environ.get("HLM_EXECUTION_TRACE_QUEUE_MAX", "8000") or "8000")
_MAX_JSON_CHARS = int(os.environ.get("HLM_EXECUTION_TRACE_MAX_EVENT_CHARS", "120000") or "120000")


def execution_trace_mode() -> str:
    raw = str(os.environ.get("HLM_EXECUTION_TRACE_MODE", MODE_OFF) or MODE_OFF).strip().upper()
    if raw in (MODE_OFF, MODE_STANDARD, MODE_NORMAL, MODE_DEBUG, MODE_FULL):
        return raw
    return MODE_OFF


def execution_trace_mode_family() -> str:
    """STANDARD and NORMAL share the same emit family."""
    mode = execution_trace_mode()
    if mode == MODE_NORMAL:
        return MODE_STANDARD
    return mode


def trace_is_active() -> bool:
    return execution_trace_mode() != MODE_OFF


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def new_trace_id() -> str:
    return f"hlm-tr-{uuid.uuid4().hex}"


def new_event_id() -> str:
    return f"hlm-ev-{uuid.uuid4().hex[:20]}"


def resolve_trace_dir() -> Path:
    parent = Path(__file__).resolve().parent / "user_data"
    raw = os.environ.get("HLM_EXECUTION_TRACE_DIR", "").strip()
    path = Path(raw).expanduser().resolve() if raw else parent / "hlm_execution_trace_v1"
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


def central_trace_path(*, symbol: str, live_setup_id: str) -> Path:
    sym = symbol.upper().replace("/", "_") or "UNKNOWN"
    sid = str(live_setup_id or "unknown").replace("/", "_")
    return resolve_trace_dir() / f"{sym}_{sid}_e2e_execution_trace.jsonl"


def bind_trace_context(
    *,
    trace_id: str | None = None,
    parent_event_id: str | None = None,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    trade_generation: int | None = None,
    correlation_id: str | None = None,
    action_id: str | None = None,
    message_correlation_id: str | None = None,
    exchange_message_id: str | None = None,
    data_row_index: int | None = None,
    connection_epoch: int | str | None = None,
    connection_instance_id: str | None = None,
    worker_tick_id: str | None = None,
    request_id: str | None = None,
    lifecycle_transition_id: str | None = None,
    account_environment: str | None = None,
    category: str | None = None,
    topic: str | None = None,
    setup_id: str | None = None,
    order_link_generation: int | str | None = None,
    physical_position_idx: int | None = None,
    strategy_role: str | None = None,
    order_id: str | None = None,
    order_link_id: str | None = None,
    exec_id: str | None = None,
) -> TraceContext:
    cur = _ctx.get() or TraceContext()
    if trace_id:
        cur.trace_id = trace_id
    elif not cur.trace_id:
        cur.trace_id = new_trace_id()
    if parent_event_id is not None:
        cur.parent_event_id = parent_event_id
    if symbol:
        cur.symbol = symbol.upper()
    if live_setup_id:
        cur.live_setup_id = live_setup_id
    if trade_generation is not None:
        cur.trade_generation = trade_generation
    if correlation_id:
        cur.correlation_id = correlation_id
    if action_id:
        cur.action_id = action_id
    if message_correlation_id:
        cur.message_correlation_id = message_correlation_id
        if not cur.correlation_id:
            cur.correlation_id = message_correlation_id
    if exchange_message_id:
        cur.exchange_message_id = exchange_message_id
    if data_row_index is not None:
        cur.data_row_index = int(data_row_index)
    if connection_epoch is not None:
        try:
            cur.connection_epoch = int(connection_epoch)
        except (TypeError, ValueError):
            pass
    if connection_instance_id:
        cur.connection_instance_id = connection_instance_id
    if worker_tick_id:
        cur.worker_tick_id = worker_tick_id
    if request_id:
        cur.request_id = request_id
    if lifecycle_transition_id:
        cur.lifecycle_transition_id = lifecycle_transition_id
    if account_environment:
        cur.account_environment = account_environment
    if category:
        cur.category = category
    if topic:
        cur.topic = topic
    if setup_id:
        cur.setup_id = setup_id
    if order_link_generation is not None:
        try:
            cur.order_link_generation = int(order_link_generation)
        except (TypeError, ValueError):
            pass
    if physical_position_idx is not None:
        cur.physical_position_idx = int(physical_position_idx)
    if strategy_role:
        cur.strategy_role = strategy_role
    if order_id:
        cur.order_id = order_id
    if order_link_id:
        cur.order_link_id = order_link_id
    if exec_id:
        cur.exec_id = exec_id
    _ctx.set(cur)
    return cur


def current_trace_context() -> TraceContext:
    return _ctx.get() or TraceContext(trace_id=new_trace_id())


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return format(obj, "f")
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError(type(obj).__name__)


def _redact_embedded_json_strings(text: str, *, depth: int) -> str:
    if depth > 4 or len(text) < 2:
        return text
    stripped = text.strip()
    if not (
        (stripped.startswith("{") and stripped.endswith("}"))
        or (stripped.startswith("[") and stripped.endswith("]"))
    ):
        return text
    try:
        parsed = json.loads(stripped)
    except (json.JSONDecodeError, TypeError, ValueError):
        return text
    redacted = sanitize_for_trace(parsed, depth=depth + 1)
    try:
        return json.dumps(redacted, default=_json_default)
    except Exception:
        return text


def sanitize_for_trace(value: Any, *, depth: int = 0) -> Any:
    if depth > 12:
        return "<max_depth>"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        op = str(value.get("op") or "").strip().lower()
        for k, v in value.items():
            key = str(k).lower().replace("-", "_")
            if key in _REDACT_KEYS or "secret" in key or key.endswith("_sign"):
                out[str(k)] = "<redacted>"
            elif op == "auth" and key in ("args", "api_key", "expires"):
                out[str(k)] = "<redacted>"
            else:
                out[str(k)] = sanitize_for_trace(v, depth=depth + 1)
        return out
    if isinstance(value, list):
        return [sanitize_for_trace(x, depth=depth + 1) for x in value[:200]]
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, str):
            if len(value) > 16000:
                value = value[:16000] + "…<truncated>"
            stripped = value.strip()
            if stripped.startswith("{") or stripped.startswith("["):
                return _redact_embedded_json_strings(value, depth=depth)
            if re.search(
                r"(api[_-]?key|secret|sign|signature|authorization|password|token)",
                value,
                flags=re.IGNORECASE,
            ):
                return _redact_embedded_json_strings(value, depth=depth)
        return value
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)[:4000]


def _should_emit(event_type: str, stage: str) -> bool:
    mode = execution_trace_mode()
    if mode == MODE_OFF:
        return False
    if mode == MODE_FULL:
        return True
    try:
        from .hlm_execution_trace_obs_v1 import DEBUG_EVENT_TYPES, NORMAL_EVENT_TYPES
    except Exception:
        DEBUG_EVENT_TYPES = frozenset()
        NORMAL_EVENT_TYPES = frozenset()
    if event_type in DEBUG_EVENT_TYPES:
        return mode == MODE_DEBUG
    if event_type in NORMAL_EVENT_TYPES:
        return True
    if event_type in _STANDARD_EVENT_TYPES:
        return True
    if mode in (MODE_STANDARD, MODE_NORMAL, MODE_DEBUG) and stage in (
        "bybit_rest",
        "bybit_ws_raw",
        "worker",
        "order_engine",
        "session_persist",
    ):
        return True
    return False


def _ensure_writer() -> None:
    global _WRITER_STARTED
    with _WRITER_LOCK:
        if _WRITER_STARTED:
            return
        t = threading.Thread(target=_writer_loop, name="hlm-execution-trace-writer", daemon=True)
        t.start()
        _WRITER_STARTED = True


def _rotate_if_needed(path: Path) -> None:
    try:
        max_mb = float(os.environ.get("HLM_EXECUTION_TRACE_MAX_MB", "256") or "256")
    except ValueError:
        max_mb = 256.0
    if max_mb <= 0 or not path.is_file():
        return
    if path.stat().st_size < max_mb * 1024 * 1024:
        return
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rotated = path.with_name(f"{path.stem}_{ts}{path.suffix}")
    path.rename(rotated)
    retain = int(os.environ.get("HLM_EXECUTION_TRACE_RETENTION_FILES", "12") or "12")
    if retain > 0:
        siblings = sorted(path.parent.glob(f"{path.stem}_*{path.suffix}"), key=lambda p: p.stat().st_mtime)
        for old in siblings[:-retain]:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass


def _writer_loop() -> None:
    batch: list[dict[str, Any]] = []
    last_flush = time.monotonic()
    while True:
        try:
            item = _QUEUE.get(timeout=0.25)
        except queue.Empty:
            item = None
        if item is None and batch:
            _flush_batch(batch)
            batch = []
            last_flush = time.monotonic()
            continue
        if item is None:
            continue
        batch.append(item)
        if len(batch) >= 40 or (time.monotonic() - last_flush) > 0.5:
            _flush_batch(batch)
            batch = []
            last_flush = time.monotonic()


def _flush_batch(batch: list[dict[str, Any]]) -> None:
    if not batch:
        return
    by_path: dict[Path, list[dict[str, Any]]] = {}
    for row in batch:
        sym = str(row.get("symbol") or "")
        sid = str(row.get("live_setup_id") or "")
        path = central_trace_path(symbol=sym, live_setup_id=sid) if sym and sid else resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl"
        by_path.setdefault(path, []).append(row)
    try:
        from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

        for path, rows in by_path.items():
            assert_hlm_state_write_allowed(path)
            try:
                _rotate_if_needed(path)
            except Exception:
                _METRICS["rotation_errors"] += 1
            created = not path.is_file()
            with path.open("a", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row, default=_json_default, sort_keys=False) + "\n")
                    _METRICS["written"] += 1
            try:
                if created or path.stat().st_mode & 0o077:
                    path.chmod(0o600)
            except OSError:
                pass
        _METRICS["last_flush_mono"] = time.monotonic()
    except Exception:
        _METRICS["writer_errors"] += 1


def trace_emit(
    *,
    stage: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
    event_id: str | None = None,
    parent_event_id: str | None = None,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    trade_generation: int | None = None,
    action_id: str | None = None,
    data_row_index: int | None = None,
) -> dict[str, Any] | None:
    if not _should_emit(event_type, stage):
        _METRICS["dropped_mode_off"] += 1
        return None
    ctx = current_trace_context()
    if symbol:
        ctx.symbol = symbol.upper()
    if live_setup_id:
        ctx.live_setup_id = live_setup_id
    if trade_generation is not None:
        ctx.trade_generation = trade_generation
    if action_id:
        ctx.action_id = action_id
    if data_row_index is not None:
        ctx.data_row_index = int(data_row_index)
    _ctx.set(ctx)
    eid = event_id or new_event_id()
    row: dict[str, Any] = {
        "ts_utc": _utc_now(),
        "mono_ms": round(time.monotonic() * 1000.0, 3),
        "event_id": eid,
        "parent_event_id": parent_event_id or ctx.parent_event_id,
        "trace_id": ctx.trace_id or new_trace_id(),
        "stage": stage,
        "event_type": event_type,
        "trace_mode": execution_trace_mode(),
        "symbol": ctx.symbol or symbol,
        "live_setup_id": ctx.live_setup_id or live_setup_id,
        "trade_generation": ctx.trade_generation if trade_generation is None else trade_generation,
        "correlation_id": ctx.correlation_id,
        "action_id": action_id or ctx.action_id,
        "payload": sanitize_for_trace(payload or {}),
    }
    extras = ctx.as_dict()
    for key in (
        "message_correlation_id",
        "exchange_message_id",
        "data_row_index",
        "connection_epoch",
        "connection_instance_id",
        "worker_tick_id",
        "request_id",
        "lifecycle_transition_id",
        "account_environment",
        "category",
        "topic",
        "setup_id",
        "order_link_generation",
        "physical_position_idx",
        "strategy_role",
        "order_id",
        "order_link_id",
        "exec_id",
    ):
        val = extras.get(key)
        if val is not None and key not in row:
            row[key] = val
    try:
        blob = json.dumps(row, default=_json_default)
        if len(blob) > _MAX_JSON_CHARS:
            row["payload"] = {"truncated": True, "event_type": event_type, "stage": stage}
    except Exception:
        row["payload"] = {"serialization_error": True}
    depth = _QUEUE.qsize()
    if depth > int(_METRICS.get("queue_high_water") or 0):
        _METRICS["queue_high_water"] = depth
    if depth >= _MAX_QUEUE:
        _METRICS["dropped_queue_full"] += 1
        try:
            from .hlm_execution_trace_obs_v1 import CRITICAL_EVENT_TYPES

            if event_type in CRITICAL_EVENT_TYPES:
                _METRICS["dropped_critical"] += 1
        except Exception:
            pass
        return row
    _ensure_writer()
    _QUEUE.put(row)
    _METRICS["enqueued"] += 1
    return row


def flush_execution_trace_for_tests(*, block_ms: int = 800) -> None:
    """Drain async queue synchronously (pytest only)."""
    deadline = time.monotonic() + block_ms / 1000.0
    batch: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        try:
            item = _QUEUE.get_nowait()
        except queue.Empty:
            if batch:
                _flush_batch(batch)
                batch = []
            if _QUEUE.qsize() == 0 and _METRICS["enqueued"] == _METRICS["written"]:
                return
            time.sleep(0.05)
            continue
        if item is not None:
            batch.append(item)
    if batch:
        _flush_batch(batch)


def reset_trace_metrics_for_tests() -> None:
    for key in list(_METRICS):
        _METRICS[key] = 0 if key != "last_flush_mono" else 0.0


def trace_metrics_snapshot() -> dict[str, Any]:
    return {
        **dict(_METRICS),
        "queue_depth": _QUEUE.qsize(),
        "mode": execution_trace_mode(),
        "max_queue": _MAX_QUEUE,
        "coverage_degraded": bool(
            _METRICS.get("dropped_queue_full")
            or _METRICS.get("writer_errors")
            or _METRICS.get("rotation_errors")
            or _METRICS.get("dropped_critical")
        ),
    }


def resolve_trace_routing_live_setup_id(
    body: dict[str, Any] | None,
    *,
    symbol: str | None = None,
) -> str | None:
    """Setup id for per-setup JSONL routing — explicit body/registry/preview evidence only."""
    b = body if isinstance(body, dict) else {}
    sym = str(symbol or b.get("symbol") or "").upper()
    explicit_live = str(b.get("live_setup_id") or "").strip()
    if explicit_live:
        return explicit_live
    explicit_hedge = str(b.get("hedge_setup_id") or "").strip().replace("-live", "")
    if explicit_hedge:
        from .hlm_live_store_v1 import live_setup_id_from_hedge

        return live_setup_id_from_hedge(explicit_hedge)
    if not sym:
        return None
    preview_id = str(b.get("preview_id") or "").strip()
    if preview_id:
        sid = _trace_live_setup_id_from_preview_id(sym, preview_id)
        if sid:
            return sid
    sim_id = str(b.get("sim_drawing_id") or "").strip()
    if sim_id:
        sid = _trace_live_setup_id_from_sim_drawing(sym, sim_id)
        if sid:
            return sid
    try:
        from .hlm_setup_registry_v1 import setup_id_for_symbol
        from .hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir

        reg = setup_id_for_symbol(sym)
        if reg:
            sid = live_setup_id_from_hedge(reg)
            if load_preview(sym, sid, root=resolve_live_preview_dir()):
                return sid
    except Exception:
        return None
    return None


def _trace_live_setup_id_from_preview_id(symbol: str, preview_id: str) -> str | None:
    from .hlm_live_store_v1 import resolve_live_preview_dir

    sym = symbol.upper().replace("/", "_")
    root = resolve_live_preview_dir()
    for path in root.glob(f"{sym}_*_preview.json"):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if str(doc.get("preview_id") or "") != preview_id:
            continue
        sid = str(doc.get("live_setup_id") or "").strip()
        return sid or None
    return None


def _trace_live_setup_id_from_sim_drawing(symbol: str, sim_drawing_id: str) -> str | None:
    from .hlm_setup_registry_v1 import setup_id_for_symbol
    from .hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir

    sym = symbol.upper()
    reg = setup_id_for_symbol(sym)
    if not reg:
        return None
    sid = live_setup_id_from_hedge(reg)
    preview = load_preview(sym, sid, root=resolve_live_preview_dir())
    if not preview:
        return None
    for row in preview.get("action_lines") or []:
        if str(row.get("sim_drawing_id") or "") == sim_drawing_id:
            return sid
    strat = preview.get("strategy") or {}
    if str(strat.get("initial_long_tp_drawing_id") or "") == sim_drawing_id:
        return sid
    return None


def trace_ingest_frontend_batch(body: dict[str, Any]) -> dict[str, Any]:
    events = body.get("events") if isinstance(body, dict) else None
    if not isinstance(events, list):
        return {"ok": False, "error": "events_required"}
    sym = str(body.get("symbol") or "").upper()
    sid = str(body.get("live_setup_id") or "")
    trace_id = str(body.get("trace_id") or "") or None
    if trace_id:
        bind_trace_context(trace_id=trace_id, symbol=sym or None, live_setup_id=sid or None)
    accepted = 0
    for ev in events[:500]:
        if not isinstance(ev, dict):
            continue
        raw_payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else dict(ev)
        clock = {
            k: ev.get(k)
            for k in (
                "client_wall_ms",
                "client_monotonic_ms",
                "client_mono_ms",
                "client_perf_ms",
                "client_clock_domains",
            )
            if ev.get(k) is not None
        }
        payload = dict(raw_payload)
        if clock:
            payload.setdefault("client_clock", clock)
            payload.setdefault(
                "client_clock_note",
                "client_mono_ms is wall-clock Date.now for compatibility; client_monotonic_ms is performance.now",
            )
        ev_type = str(ev.get("event_type") or "frontend_event")
        ev_sym = str(ev.get("symbol") or sym or "") or None
        ev_sid = str(ev.get("live_setup_id") or sid or "") or None
        trace_emit(
            stage=str(ev.get("stage") or "chart"),
            event_type=ev_type,
            payload=payload,
            parent_event_id=str(ev.get("parent_event_id") or "") or None,
            symbol=ev_sym,
            live_setup_id=ev_sid,
            trade_generation=int(ev["trade_generation"]) if ev.get("trade_generation") is not None else None,
        )
        try:
            from .hlm_live_chart_sync_obs_v1 import mirror_chart_frontend_trace_event

            mirror_chart_frontend_trace_event(
                event_type=ev_type,
                payload=payload,
                symbol=ev_sym,
                live_setup_id=ev_sid,
                trace_id=trace_id,
            )
        except Exception:
            pass
        accepted += 1
    return {"ok": True, "accepted": accepted, "metrics": trace_metrics_snapshot()}


def trace_api_roundtrip(
    *,
    endpoint: str,
    body: dict[str, Any] | None,
    fn: Callable[[], Any],
    symbol: str | None = None,
    live_setup_id: str | None = None,
) -> Any:
    if not trace_is_active():
        return fn()
    b = body if isinstance(body, dict) else {}
    sym = symbol or str(b.get("symbol") or "").upper()
    sid = live_setup_id or resolve_trace_routing_live_setup_id(b, symbol=sym or None) or ""
    corr = str(b.get("correlation_id") or b.get("trace_id") or "") or None
    ctx = bind_trace_context(
        trace_id=str(b.get("trace_id") or "") or new_trace_id(),
        symbol=sym or None,
        live_setup_id=sid or None,
        correlation_id=corr,
    )
    if not sid:
        cur = current_trace_context()
        cur.live_setup_id = ""
        _ctx.set(cur)
        ctx = cur
    ingress = trace_emit(
        stage="backend_http",
        event_type="api_request",
        payload={"endpoint": endpoint, "body": b},
        symbol=sym or None,
        live_setup_id=sid if sid else None,
    )
    t0 = time.monotonic()
    try:
        out = fn()
    except Exception as exc:
        trace_emit(
            stage="backend_http",
            event_type="api_response",
            parent_event_id=ingress.get("event_id") if ingress else None,
            payload={
                "endpoint": endpoint,
                "ok": False,
                "error": type(exc).__name__,
                "message": str(exc)[:500],
                "wall_ms": round((time.monotonic() - t0) * 1000.0, 2),
            },
            symbol=ctx.symbol or None,
            live_setup_id=ctx.live_setup_id or None,
        )
        raise
    trace_emit(
        stage="backend_http",
        event_type="api_response",
        parent_event_id=ingress.get("event_id") if ingress else None,
        payload={
            "endpoint": endpoint,
            "ok": bool(out.get("ok", True)) if isinstance(out, dict) else True,
            "response": out if isinstance(out, dict) else {"result_type": type(out).__name__},
            "wall_ms": round((time.monotonic() - t0) * 1000.0, 2),
        },
        symbol=ctx.symbol or None,
        live_setup_id=ctx.live_setup_id or None,
    )
    return out


def _ws_topic_is_private_trade_channel(topic: str) -> bool:
    t = topic.lower()
    if not t or "wallet" in t:
        return False
    return any(
        marker in t
        for marker in (
            "execution",
            "position",
            "order",
        )
    )


def _ws_message_symbols(message: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    topic = str(message.get("topic") or "")
    for part in topic.split("."):
        if part.upper().endswith("USDT") or part.upper().endswith("USDC"):
            out.add(part.upper())
    payload = message.get("data")
    rows = payload if isinstance(payload, list) else [payload] if isinstance(payload, dict) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or row.get("s") or "").upper()
        if sym:
            out.add(sym)
    return out


def bind_ws_trace_context(message: dict[str, Any]) -> dict[str, Any]:
    """Bind trace to owned REAL session when WS symbol is unambiguous (no trading logic)."""
    info: dict[str, Any] = {"symbols": sorted(_ws_message_symbols(message)), "bound": False}
    try:
        from .hlm_autonomous_session_scan_v1 import iter_owned_real_sessions

        sessions = list(iter_owned_real_sessions())
    except Exception:
        info["bind_error"] = "session_scan_failed"
        return info
    syms = _ws_message_symbols(message)
    if not syms or not sessions:
        info["unbound_reason"] = "no_symbol_or_no_sessions"
        return info
    candidates: list[tuple[str, str]] = []
    for sym, sid, _doc in sessions:
        if sym.upper() in syms:
            candidates.append((sym.upper(), sid))
    if len(candidates) == 1:
        sym, sid = candidates[0]
        bind_trace_context(symbol=sym, live_setup_id=sid)
        info.update({"bound": True, "symbol": sym, "live_setup_id": sid})
        return info
    ctx = current_trace_context()
    ctx.symbol = ""
    ctx.live_setup_id = ""
    _ctx.set(ctx)
    info["cleared_stale_ws_context"] = True
    if len(candidates) > 1:
        info["unbound_reason"] = "ambiguous_multi_session"
        info["candidates"] = candidates
        return info
    info["unbound_reason"] = "symbol_not_owned"
    return info


def accounting_state_snapshot(state: Any) -> dict[str, Any]:
    if state is None:
        return {"present": False}
    out: dict[str, Any] = {"present": True}
    for attr in ("long_qty", "short_qty", "long_avg", "short_avg", "hedge_setup_id", "symbol"):
        if hasattr(state, attr):
            val = getattr(state, attr)
            out[attr] = format(val, "f") if isinstance(val, Decimal) else val
    return out


def trace_accounting_flow(
    *,
    event_type: str,
    payload: dict[str, Any],
    symbol: str | None = None,
    live_setup_id: str | None = None,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    trace_emit(
        stage="worker",
        event_type=event_type,
        payload=payload,
        symbol=symbol,
        live_setup_id=live_setup_id,
    )


def trace_cancel_path(
    *,
    path_id: str,
    symbol: str,
    live_setup_id: str | None,
    payload: dict[str, Any],
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    trace_emit(
        stage="worker",
        event_type="cancel_path",
        payload={"path_id": path_id, **payload},
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
    )


def trace_positions_rest_chain(
    *,
    symbol: str,
    steps: list[dict[str, Any]],
    live_setup_id: str | None = None,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    trace_emit(
        stage="bybit_rest",
        event_type="positions_rest_chain",
        payload={"symbol": symbol.upper(), "steps": steps},
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
    )


def trace_reconcile_positions_outcome(
    *,
    symbol: str,
    outcome: dict[str, Any],
    live_setup_id: str | None = None,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    trace_emit(
        stage="bybit_rest",
        event_type="reconcile_positions_outcome",
        payload=outcome,
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
    )


def _attach_http_session_trace(om: Any) -> None:
    if getattr(om, "_hlm_session_transport_traced", False):
        return
    session = getattr(om, "_session", None)
    if session is None:
        return
    try:
        om._hlm_last_transport = {}
    except Exception:
        return

    def _record(method: str, url: str, entry: dict[str, Any]) -> None:
        try:
            om._hlm_last_transport["last"] = entry
        except Exception:
            pass
        if not _should_emit("bybit_transport", "bybit_rest"):
            return
        trace_emit(
            stage="bybit_rest",
            event_type="bybit_transport",
            payload={"http_method": method, "url": url, **entry},
        )

    orig_get = session.get
    orig_post = session.post

    def probed_get(url: str, *args: Any, **kwargs: Any) -> Any:
        entry: dict[str, Any] = {}
        t0 = time.monotonic()
        try:
            resp = orig_get(url, *args, **kwargs)
            entry["http_status"] = int(getattr(resp, "status_code", 0) or 0)
            text = getattr(resp, "text", "") or ""
            entry["raw_body_preview"] = text[:8000]
            try:
                body = resp.json()
                entry["bybit_retCode"] = body.get("retCode")
                entry["bybit_retMsg"] = body.get("retMsg")
            except Exception as exc:
                entry["json_parse_error"] = type(exc).__name__
            entry["wall_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
            _record("GET", str(url), entry)
            return resp
        except Exception as exc:
            entry["exception"] = type(exc).__name__
            entry["exception_msg"] = str(exc)[:500]
            entry["wall_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
            _record("GET", str(url), entry)
            raise

    def probed_post(url: str, *args: Any, **kwargs: Any) -> Any:
        entry: dict[str, Any] = {}
        t0 = time.monotonic()
        try:
            resp = orig_post(url, *args, **kwargs)
            entry["http_status"] = int(getattr(resp, "status_code", 0) or 0)
            text = getattr(resp, "text", "") or ""
            entry["raw_body_preview"] = text[:8000]
            try:
                body = resp.json()
                entry["bybit_retCode"] = body.get("retCode")
                entry["bybit_retMsg"] = body.get("retMsg")
            except Exception as exc:
                entry["json_parse_error"] = type(exc).__name__
            entry["wall_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
            _record("POST", str(url), entry)
            return resp
        except Exception as exc:
            entry["exception"] = type(exc).__name__
            entry["exception_msg"] = str(exc)[:500]
            entry["wall_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
            _record("POST", str(url), entry)
            raise

    session.get = probed_get  # type: ignore[method-assign]
    session.post = probed_post  # type: ignore[method-assign]
    try:
        om._hlm_session_transport_traced = True
    except Exception:
        pass


def _attach_fetch_positions_trace(om: Any) -> None:
    if getattr(om, "_hlm_fetch_positions_traced", False) or not hasattr(om, "fetch_positions"):
        return
    import types

    orig = om.fetch_positions

    def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
        out = orig(*args, **kwargs)
        transport = dict(getattr(self, "_hlm_last_transport", {}).get("last") or {})
        outcome = dict(getattr(self, "last_get_outcome", None) or {})
        get_return_none = bool(outcome and not outcome.get("ok")) or transport.get("bybit_retCode") not in (
            0,
            "0",
            None,
        ) or transport.get("http_status") not in (200, None)
        trace_emit(
            stage="bybit_rest",
            event_type="fetch_positions_return",
            payload={
                "symbol": args[0] if args else kwargs.get("symbol"),
                "return_type": type(out).__name__,
                "return_len": len(out) if isinstance(out, list) else None,
                "return_is_empty_list": isinstance(out, list) and len(out) == 0,
                "last_transport": transport,
                "last_get_outcome": outcome or None,
                "inferred_get_failure_to_empty_list": get_return_none and isinstance(out, list) and len(out) == 0,
            },
        )
        if isinstance(out, list) and len(out) == 0 and get_return_none:
            trace_positions_rest_chain(
                symbol=str(args[0] if args else kwargs.get("symbol") or ""),
                steps=[
                    {"step": "order_manager._get", "note": "returns None on HTTP/retCode/exception"},
                    {"step": "fetch_positions", "return": "[]"},
                    {"step": "reconcile_positions", "note": "P2A: ok=False when positions_read fails"},
                ],
            )
        return out

    om.fetch_positions = types.MethodType(wrapped, om)
    try:
        om._hlm_fetch_positions_traced = True
    except Exception:
        pass


def maybe_wrap_order_manager_for_trace(om: Any) -> Any:
    """Patch instance _get/_post so internal OM methods cannot bypass REST tracing."""
    if not trace_is_active() or getattr(om, "_hlm_trace_wrapped", False):
        return om
    if not hasattr(om, "_post") and not hasattr(om, "_get"):
        return om
    import types

    orig_post = getattr(om, "_hlm_trace_orig_post", None)
    if orig_post is None and hasattr(om, "_post"):
        orig_post = om._post
        try:
            om._hlm_trace_orig_post = orig_post
        except Exception:
            pass
    orig_get = getattr(om, "_hlm_trace_orig_get", None)
    if orig_get is None and hasattr(om, "_get"):
        orig_get = om._get
        try:
            om._hlm_trace_orig_get = orig_get
        except Exception:
            pass

    def _traced_post(self: Any, path: str, body: str, timeout: int = 10) -> Any:
        ctx = current_trace_context()
        parent = trace_emit(
            stage="bybit_rest",
            event_type="bybit_request",
            payload={"method": "POST", "path": path, "body_raw": body[:8000]},
        )
        t0 = time.monotonic()
        data = self._hlm_trace_orig_post(path, body, timeout=timeout)
        transport = dict(getattr(self, "_hlm_last_transport", {}).get("last") or {})
        trace_emit(
            stage="bybit_rest",
            event_type="bybit_response",
            parent_event_id=parent.get("event_id") if parent else None,
            payload={
                "method": "POST",
                "path": path,
                "wall_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "response": data,
                "last_transport": transport,
                "last_post_error": getattr(self, "last_post_error", None),
            },
            symbol=ctx.symbol or None,
            live_setup_id=ctx.live_setup_id or None,
        )
        trace_emit(
            stage="bybit_rest",
            event_type="bybit_method_return",
            parent_event_id=parent.get("event_id") if parent else None,
            payload={
                "method": "POST",
                "path": path,
                "_post_return_is_none": data is None,
                "last_transport": transport,
            },
            symbol=ctx.symbol or None,
            live_setup_id=ctx.live_setup_id or None,
        )
        return data

    def _traced_get(
        self: Any,
        path: str,
        params: dict[str, Any] | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        ctx = current_trace_context()
        parent = trace_emit(
            stage="bybit_rest",
            event_type="bybit_request",
            payload={"method": "GET", "path": path, "params": params or {}},
        )
        t0 = time.monotonic()
        data = self._hlm_trace_orig_get(path, params, *args, **kwargs)
        transport = dict(getattr(self, "_hlm_last_transport", {}).get("last") or {})
        trace_emit(
            stage="bybit_rest",
            event_type="bybit_response",
            parent_event_id=parent.get("event_id") if parent else None,
            payload={
                "method": "GET",
                "path": path,
                "wall_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "response": data,
                "last_transport": transport,
            },
            symbol=ctx.symbol or None,
            live_setup_id=ctx.live_setup_id or None,
        )
        trace_emit(
            stage="bybit_rest",
            event_type="bybit_method_return",
            parent_event_id=parent.get("event_id") if parent else None,
            payload={
                "method": "GET",
                "path": path,
                "_get_return_is_none": data is None,
                "last_transport": transport,
            },
            symbol=ctx.symbol or None,
            live_setup_id=ctx.live_setup_id or None,
        )
        return data

    if orig_post is not None:
        om._post = types.MethodType(_traced_post, om)
    if orig_get is not None:
        om._get = types.MethodType(_traced_get, om)
    _attach_http_session_trace(om)
    _attach_fetch_positions_trace(om)
    try:
        om._hlm_trace_wrapped = True
    except Exception:
        pass
    return om


def trace_ws_message_raw(message: dict[str, Any]) -> None:
    if execution_trace_mode() != MODE_FULL:
        return
    topic = str(message.get("topic") or "")
    if not _ws_topic_is_private_trade_channel(topic):
        return
    bind_info = bind_ws_trace_context(message)
    ctx = current_trace_context()
    sym = ctx.symbol or (bind_info.get("symbol") if bind_info.get("bound") else None)
    sid = ctx.live_setup_id if bind_info.get("bound") else None
    topic_lower = topic.lower()
    if "order" in topic_lower and "execution" not in topic_lower:
        event_type = "ws_order_raw"
    elif "position" in topic_lower:
        event_type = "ws_position_raw"
    else:
        event_type = "ws_execution_raw"
    trace_emit(
        stage="bybit_ws_raw",
        event_type=event_type,
        payload={"topic": topic, "message": message, "ws_bind": bind_info},
        symbol=str(sym or "") or None,
        live_setup_id=str(sid or "") or None,
    )


def trace_ws_parser_rejection(
    reason: str,
    *,
    topic: str = "",
    detail: dict[str, Any] | None = None,
) -> None:
    trace_emit(
        stage="ws_parser",
        event_type="ws_parser_rejected",
        payload={"reason": reason, "topic": topic, **(detail or {})},
    )


def trace_order_pipeline_stage(
    *,
    stage: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
) -> None:
    trace_emit(stage=stage, event_type=event_type, payload=payload)


def pending_intent_trace_snapshot(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if not raw or not isinstance(raw, dict):
        return None
    try:
        from .hlm_trade_coordinator_v1 import normalize_pending_intent

        pi = normalize_pending_intent(raw)
    except Exception:
        pi = dict(raw)
    if not pi or not pi.get("action_id"):
        return None
    return {
        "schema": pi.get("schema"),
        "action_id": pi.get("action_id"),
        "action": pi.get("action"),
        "status": pi.get("status"),
        "outcome": pi.get("outcome"),
        "order_id": pi.get("order_id"),
        "order_link_id": pi.get("order_link_id"),
        "started_at": pi.get("started_at"),
        "finished_at": pi.get("finished_at"),
        "trade_generation": pi.get("trade_generation"),
    }


def _session_trace_snapshot(doc: dict[str, Any] | None) -> dict[str, Any]:
    if not doc:
        return {}
    lifecycle = doc.get("hedge_lifecycle_p1hfg") if isinstance(doc.get("hedge_lifecycle_p1hfg"), dict) else {}
    acct = doc.get("accounting") if isinstance(doc.get("accounting"), dict) else {}
    be = doc.get("combined_be") if isinstance(doc.get("combined_be"), dict) else {}
    order_map = doc.get("order_map") if isinstance(doc.get("order_map"), dict) else {}
    pi_snap = pending_intent_trace_snapshot(doc.get("pending_intent") if isinstance(doc.get("pending_intent"), dict) else None)
    return {
        "entry_submit_status": doc.get("entry_submit_status"),
        "entry_terminal_outcome": doc.get("entry_terminal_outcome"),
        "real_session_active": doc.get("real_session_active"),
        "order_map_keys": list(order_map.keys()),
        "order_map": order_map,
        "hedge_lifecycle": lifecycle,
        "accounting_long_qty": acct.get("long_qty"),
        "accounting_short_qty": acct.get("short_qty"),
        "combined_be": be,
        "worker_position_hint": doc.get("worker_position_hint"),
        "trade_generation": doc.get("trade_generation"),
        "state_revision": doc.get("state_revision"),
        "pending_intent": pi_snap,
    }


def _order_identity_from_session(
    session_doc: dict[str, Any] | None,
    *,
    action: str,
) -> dict[str, Any]:
    if not session_doc:
        return {}
    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    pi = pending_intent_trace_snapshot(session_doc.get("pending_intent") if isinstance(session_doc.get("pending_intent"), dict) else None) or {}
    out: dict[str, Any] = {}
    if pi.get("order_id"):
        out["order_id"] = pi.get("order_id")
    if pi.get("order_link_id"):
        out["order_link_id"] = pi.get("order_link_id")
    lc = session_doc.get("hedge_lifecycle_p1hfg") if isinstance(session_doc.get("hedge_lifecycle_p1hfg"), dict) else {}
    act = str(action or "")
    if act in ("MAIN_LONG_OPEN", "ENTRY_LIMIT_AMEND"):
        row = omap.get(LIVE_ENTRY_REF) or {}
        out.setdefault("order_id", row.get("order_id"))
        out.setdefault("order_link_id", row.get("order_link_id"))
    elif act.startswith("HEDGE_") or act in ("RE_HEDGE_50", "REHEDGE_QTY_AMEND", "CLOSE_REST_CANCEL"):
        if lc.get("hedge_order_id"):
            out.setdefault("order_id", lc.get("hedge_order_id"))
        if lc.get("hedge_order_link_id"):
            out.setdefault("order_link_id", lc.get("hedge_order_link_id"))
    return {k: v for k, v in out.items() if v}


def trace_coordinator_write_gate(
    *,
    authorized: bool,
    enforcement: str,
    requested_action: str,
    reason: str | None,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any] | None,
    action_id: str | None = None,
    source_path: str = "enforcement_gate",
    main_state: str | None = None,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    doc = session_doc or {}
    sym = symbol.upper()
    sid = str(live_setup_id or doc.get("live_setup_id") or "")
    if main_state is None:
        try:
            from .hlm_central_state_snapshot_v1 import derive_hlm_main_state

            main_state = derive_hlm_main_state(doc, open_orders=[]).get("main_state")
        except Exception:
            main_state = doc.get("hlm_main_state")
    trade_gen = doc.get("trade_generation")
    if action_id:
        bind_trace_context(
            symbol=sym,
            live_setup_id=sid or None,
            trade_generation=int(trade_gen) if trade_gen is not None else None,
            action_id=str(action_id),
        )
    trace_emit(
        stage="validation",
        event_type="coordinator_write_gate",
        payload={
            "authorized": bool(authorized),
            "enforcement": enforcement,
            "requested_action": requested_action,
            "reason": reason,
            "source_path": source_path,
            "main_state": main_state,
            "state_revision": doc.get("state_revision"),
            "trade_generation": trade_gen,
            "action_id": action_id,
            "order_identity": _order_identity_from_session(doc, action=requested_action),
            "pending_intent": pending_intent_trace_snapshot(doc.get("pending_intent") if isinstance(doc.get("pending_intent"), dict) else None),
        },
        symbol=sym,
        live_setup_id=sid or None,
        trade_generation=int(trade_gen) if trade_gen is not None else None,
        action_id=action_id,
    )


def trace_pending_intent_transition(
    *,
    transition: str,
    symbol: str,
    live_setup_id: str,
    action: str | None = None,
    action_id: str | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
    outcome: str | None = None,
    persist_ok: bool | None = None,
    reason: str | None = None,
    order_id: str | None = None,
    order_link_id: str | None = None,
    trade_generation: int | str | None = None,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    sym = symbol.upper()
    aid = action_id or (current_trace_context().action_id if current_trace_context() else None)
    if aid:
        bind_trace_context(symbol=sym, live_setup_id=live_setup_id, action_id=str(aid))
    trace_emit(
        stage="session_persist",
        event_type="pending_intent_transition",
        payload={
            "transition": transition,
            "action": action,
            "action_id": aid,
            "from_status": from_status,
            "to_status": to_status,
            "outcome": outcome,
            "persist_ok": persist_ok,
            "reason": reason,
            "order_id": order_id,
            "order_link_id": order_link_id,
        },
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=int(trade_generation) if trade_generation is not None else None,
        action_id=aid,
    )


def _order_confirmation_event_type(*, operation: str, result: dict[str, Any]) -> tuple[str, bool]:
    op = str(operation or "").lower()
    r = result or {}
    if op == "create":
        ok = bool(r.get("create_confirmed") or r.get("conditional_confirmed"))
        return ("order_create_confirmed" if ok else "order_create_confirm_failed", ok)
    if op == "amend":
        ok = bool(r.get("price_confirmed") or r.get("confirmed"))
        return ("order_amend_confirmed" if ok else "order_amend_confirm_failed", ok)
    if op == "cancel":
        ok = bool(r.get("terminal_confirmed"))
        return ("order_cancel_terminal_confirmed" if ok else "order_cancel_terminal_confirm_failed", ok)
    ok = bool(r.get("ok"))
    return ("order_confirmation" if ok else "order_confirm_failed", ok)


def trace_order_confirmation_result(
    *,
    operation: str,
    symbol: str,
    result: dict[str, Any],
    order_id: str | None = None,
    order_link_id: str | None = None,
    action_id: str | None = None,
    live_setup_id: str | None = None,
    source: str | None = None,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    sym = symbol.upper()
    r = dict(result or {})
    event_type, _ok = _order_confirmation_event_type(operation=operation, result=r)
    ctx = current_trace_context()
    aid = action_id or ctx.action_id
    oid = order_id or r.get("order_id")
    link = order_link_id or r.get("order_link_id")
    payload = {
        "operation": operation,
        "source": source,
        "confirmed": event_type.endswith("_confirmed"),
        "failure_reason": r.get("reason") or r.get("status"),
        "order_id": oid,
        "order_link_id": link,
        "normalized_status": r.get("normalized_status") or r.get("order_status"),
        "terminal_confirmed": r.get("terminal_confirmed"),
        "summary": {
            k: r.get(k)
            for k in (
                "ok",
                "create_confirmed",
                "conditional_confirmed",
                "price_confirmed",
                "confirmed",
                "terminal_confirmed",
                "reason",
                "status",
                "via",
                "requested_price",
                "confirmed_price",
                "trigger_price_exchange",
                "expected_trigger",
            )
            if k in r
        },
        "requested_price": r.get("requested_price") or r.get("expected_trigger"),
        "confirmed_price": r.get("confirmed_price") or r.get("price") or r.get("trigger_price_exchange"),
    }
    trace_emit(
        stage="order_engine",
        event_type=event_type,
        payload=payload,
        symbol=sym,
        live_setup_id=live_setup_id or ctx.live_setup_id or None,
        action_id=aid,
    )
    if operation == "amend" and (payload.get("requested_price") or payload.get("confirmed_price")):
        trace_emit(
            stage="order_engine",
            event_type="native_amend_price",
            payload={
                "requested_price": payload.get("requested_price"),
                "confirmed_price": payload.get("confirmed_price"),
                "price_confirmed": r.get("price_confirmed") or r.get("confirmed"),
                "order_id": oid,
                "order_link_id": link,
                "source": source,
            },
            symbol=sym,
            live_setup_id=live_setup_id or ctx.live_setup_id or None,
            action_id=aid,
        )
    try:
        from .hlm_execution_trace_obs_v1 import emit_exchange_write_audit

        if event_type.endswith("_confirmed"):
            write_state = "exchange-confirmed"
        elif event_type.endswith("_failed"):
            write_state = "rejected"
        else:
            write_state = "acknowledged"
        emit_exchange_write_audit(
            state=write_state,
            symbol=sym,
            payload={
                "operation": operation,
                "confirmation_event": event_type,
                "ack_is_not_fill": True,
                "order_id": oid,
                "order_link_id": link,
                "action_id": aid,
                "source": source,
            },
        )
    except Exception:
        pass


def trace_position_authority_decision(
    *,
    bundle: dict[str, Any],
    previous_confirmed: dict[str, Any] | None,
    incoming: Any,
) -> None:
    sym = str(bundle.get("symbol") or "")
    sid = str(bundle.get("live_setup_id") or "")
    trace_emit(
        stage="bybit_rest_normalized",
        event_type="position_authority_decision",
        payload={
            "input_source": bundle.get("source"),
            "validity": bundle.get("data_validity"),
            "transport_status": bundle.get("transport_status"),
            "previous_confirmed_snapshot": previous_confirmed,
            "incoming_snapshot": incoming,
            "classification": {
                "long_state": bundle.get("long_state"),
                "short_state": bundle.get("short_state"),
                "freshness": bundle.get("freshness"),
            },
            "conflicts": bundle.get("conflicts"),
            "reason": bundle.get("reason"),
            "long_qty": bundle.get("long_qty"),
            "short_qty": bundle.get("short_qty"),
        },
        symbol=sym,
        live_setup_id=sid,
    )


def trace_chart_line_canonical(
    *,
    decision: str,
    drawing_id: str | None = None,
    order_id: str | None = None,
    hedge_action: str | None = None,
    representation: str | None = None,
    duplicate_suppressed: bool | None = None,
    drag_target: str | None = None,
    routing: str | None = None,
    binding_ok: bool | None = None,
    binding_detail: dict[str, Any] | None = None,
    symbol: str | None = None,
    live_setup_id: str | None = None,
) -> None:
    payload: dict[str, Any] = {
        "decision": decision,
        "drawing_id": drawing_id,
        "order_id": order_id,
        "hedge_action": hedge_action,
        "representation": representation,
    }
    if duplicate_suppressed is not None:
        payload["duplicate_suppressed"] = duplicate_suppressed
    if drag_target:
        payload["drag_target"] = drag_target
    if routing:
        payload["routing"] = routing
    if binding_ok is not None:
        payload["binding_ok"] = binding_ok
    if binding_detail:
        payload["binding_detail"] = binding_detail
    trace_emit(stage="chart", event_type="chart_line_canonical", payload=payload, symbol=symbol, live_setup_id=live_setup_id)


def trace_session_persist(
    doc: dict[str, Any],
    *,
    path: Path,
    previous: dict[str, Any] | None = None,
    pre_write_updated_at: str | None = None,
    pre_write_revision: int | str | None = None,
    central_state_dual_write: dict[str, Any] | None = None,
    session_revision_stale_catch_up: bool = False,
) -> None:
    sym = str(doc.get("symbol") or "")
    sid = str(doc.get("live_setup_id") or "")
    before = _session_trace_snapshot(previous)
    after = _session_trace_snapshot(doc)
    prev_long = before.get("accounting_long_qty")
    long_flat_transition = False
    try:
        if prev_long is not None and Decimal(str(prev_long)) > 0 and Decimal(str(after.get("accounting_long_qty") or "0")) == 0:
            long_flat_transition = True
    except Exception:
        pass
    stale_overwrite_risk = False
    prev_ut = pre_write_updated_at if pre_write_updated_at is not None else (previous.get("updated_at") if previous else None)
    new_ut = doc.get("updated_at")
    if prev_ut and new_ut:
        try:
            stale_overwrite_risk = str(prev_ut) > str(new_ut)
        except Exception:
            pass
    if pre_write_revision is not None:
        new_rev = doc.get("state_revision")
        try:
            if new_rev is not None and int(new_rev) < int(pre_write_revision):
                stale_overwrite_risk = True
        except (TypeError, ValueError):
            pass
    payload: dict[str, Any] = {
        "path": str(path),
        "before": before,
        "after": after,
        "long_to_flat_transition": long_flat_transition,
        "stale_overwrite_risk": stale_overwrite_risk or session_revision_stale_catch_up,
        "session_revision_stale_catch_up": session_revision_stale_catch_up,
        "previous_updated_at": prev_ut,
        "pre_write_revision": pre_write_revision,
        "new_updated_at": new_ut,
        "new_revision": doc.get("state_revision"),
        "hlm_main_state": doc.get("hlm_main_state"),
        "hlm_legacy_main_state_hint": doc.get("hlm_legacy_main_state_hint"),
    }
    if central_state_dual_write is not None:
        payload["central_state_dual_write"] = {
            "hlm_main_state": central_state_dual_write.get("main_state"),
            "legacy_main_state_hint": central_state_dual_write.get("legacy_main_state_hint"),
            "dual_write_mismatch": central_state_dual_write.get("dual_write_mismatch"),
            "derivation_reasons": central_state_dual_write.get("derivation_reasons"),
            "order_substates": central_state_dual_write.get("order_substates"),
            "flat_evidence": central_state_dual_write.get("flat_evidence"),
        }
    elif execution_trace_mode() == MODE_FULL:
        try:
            from .hlm_central_state_snapshot_v1 import dual_write_trace_payload

            payload["central_state_dual_write"] = dual_write_trace_payload(doc)
        except Exception:
            pass
    if execution_trace_mode() != MODE_FULL:
        payload = {
            "path": str(path),
            "entry_submit_status": doc.get("entry_submit_status"),
            "order_map_keys": list((doc.get("order_map") or {}).keys()),
            "hedge_state": (doc.get("hedge_lifecycle_p1hfg") or {}).get("hedge_state"),
        }
    trace_emit(
        stage="session_persist",
        event_type="session_saved",
        payload=payload,
        symbol=sym,
        live_setup_id=sid,
    )


def trace_positions_normalize_step(
    *,
    symbol: str,
    raw_bundle: dict[str, Any] | None,
    normalized: dict[str, Any],
    source: str = "normalize_reconcile_positions_bundle",
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    trace_emit(
        stage="bybit_rest_normalized",
        event_type="positions_normalize",
        payload={
            "symbol": symbol.upper(),
            "source": source,
            "rest_raw_positions_bundle": raw_bundle,
            "normalized": {
                "ok": normalized.get("ok"),
                "reason": normalized.get("reason"),
                "long_qty": format(normalized.get("long_qty"), "f")
                if isinstance(normalized.get("long_qty"), Decimal)
                else normalized.get("long_qty"),
                "short_qty": format(normalized.get("short_qty"), "f")
                if isinstance(normalized.get("short_qty"), Decimal)
                else normalized.get("short_qty"),
                "long_rows_count": len(normalized.get("long_rows") or []),
                "short_rows_count": len(normalized.get("short_rows") or []),
            },
        },
        symbol=symbol.upper(),
    )


def trace_hedge_cancel_authorization_decision(
    *,
    source_path: str,
    symbol: str,
    live_setup_id: str | None,
    trade_generation: Any,
    position_authority: dict[str, Any] | None,
    exit_evidence: dict[str, Any] | None,
    allowed: bool,
    reason: str | None,
    cancel_plan: dict[str, Any] | None,
    actual_exchange_writes: int = 0,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    trace_emit(
        stage="worker",
        event_type="hedge_cancel_authorization",
        payload={
            "source_path": source_path,
            "trade_generation": trade_generation,
            "allowed": allowed,
            "blocked_reason": reason,
            "actual_exchange_writes": actual_exchange_writes,
            "position_authority": sanitize_for_trace(position_authority or {}),
            "exit_evidence": sanitize_for_trace(exit_evidence or {}),
            "cancel_plan": sanitize_for_trace(
                {
                    "pending_count": (cancel_plan or {}).get("pending_count"),
                    "open_orders_snapshot_ok": (cancel_plan or {}).get("open_orders_snapshot_ok"),
                    "pending_cancels": [
                        {
                            "live_line_ref": p.get("live_line_ref"),
                            "order_id": p.get("order_id"),
                            "order_link_id": p.get("order_link_id"),
                            "ownership_ok": p.get("ownership_ok"),
                        }
                        for p in (cancel_plan or {}).get("pending_cancels") or []
                    ],
                }
            ),
        },
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
    )


def trace_trade_coordinator_shadow(
    *,
    symbol: str,
    live_setup_id: str | None,
    payload: dict[str, Any],
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    trace_emit(
        stage="worker",
        event_type="trade_coordinator_shadow",
        payload=sanitize_for_trace(payload),
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
    )


def trace_position_cancel_assessment(
    *,
    symbol: str,
    live_setup_id: str | None,
    assessment: dict[str, Any],
    inputs: dict[str, Any] | None = None,
) -> None:
    if execution_trace_mode() == MODE_OFF:
        return
    assess = dict(assessment)
    for k in ("long_qty", "short_qty"):
        if isinstance(assess.get(k), Decimal):
            assess[k] = format(assess[k], "f")
    trace_emit(
        stage="worker",
        event_type="cancel_position_assessment",
        payload={
            "assessment": assess,
            "inputs": sanitize_for_trace(inputs or {}),
            "allow_hedge_open_cancel": assessment.get("allow_hedge_open_cancel"),
        },
        symbol=symbol.upper(),
        live_setup_id=live_setup_id or None,
    )