"""TG44 trace-driven replay driver (orchestration only — productive APIs, P5 FakeOM)."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

ReplayMode = Literal["deterministic", "production_parity"]
PreviewVariant = Literal["post_finalize", "stale"]

TG44_ENTRY_EXEC = "df5bcab2-c63c-593c-b223-57717d2c3a3d"

_MILESTONE_EXPECTED: dict[str, dict[str, Any]] = {
    "M01": {"label": "START", "expected": "real_session_active after live_start"},
    "M02": {"label": "ENTRY_FILL", "expected": "entry fill via ingest + reconcile"},
    "M03": {"label": "HEDGE_ORDER", "expected": "hedge order confirmed"},
    "M04": {"label": "INITIAL_TP", "expected": "initial TP transport"},
    "M05": {"label": "HEDGE_FILL", "expected": "hedge fill HEDGE_OPEN_50 identity"},
    "M06": {"label": "DYNAMIC_BE", "expected": "BE projection active"},
    "M07": {"label": "PARTIAL_AMEND", "expected": "partial amend path"},
    "M08": {"label": "AMEND_FILL_RACE", "expected": "race ordering preserved"},
    "M09": {"label": "PARTIAL_FILL_RETIREMENT", "expected": "partial fill booked"},
    "M10": {"label": "CLOSE_REST", "expected": "close rest submitted"},
    "M11": {"label": "BE_RECENTER", "expected": "BE recenter transport"},
    "M12": {"label": "TERMINAL_FILLS", "expected": "terminal fills booked"},
    "M13": {"label": "FLAT", "expected": "position flat 0/0 via reconcile"},
    "M14": {"label": "ACCOUNTING_RETIREMENT", "expected": "no accounting recovery pending"},
}


@dataclass
class MilestoneRecord:
    milestone_id: str
    label: str
    ingress_event: str
    productive_path: str
    expected_state: str
    actual_state: dict[str, Any]
    verdict: str
    replay_ms: float
    notes: str = ""


@dataclass
class Tg44ReplayResult:
    mode: ReplayMode
    preview_variant: PreviewVariant
    milestones: list[MilestoneRecord] = field(default_factory=list)
    trace_order_events: list[str] = field(default_factory=list)
    ws_ingress_count: int = 0
    ws_ingress_historical: int = 0
    ws_ingress_terminal_rest: int = 0
    worker_tick_count: int = 0
    live_start_outcome: dict[str, Any] | None = None


def apply_replay_mode_env(monkeypatch: Any, mode: ReplayMode) -> None:
    if mode == "deterministic":
        monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "0")
        monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    else:
        monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "1")
        monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "1")


class Tg44TraceReplayDriver:
    def __init__(
        self,
        *,
        monkeypatch: Any,
        iso: dict[str, Any],
        symbol: str,
        live_setup_id: str,
        hedge_setup_id: str,
        trade_generation: int,
        timeline: list[dict[str, Any]],
        preview: dict[str, Any],
        mode: ReplayMode,
        preview_variant: PreviewVariant = "post_finalize",
        export_dir: Path | None = None,
    ) -> None:
        self._monkeypatch = monkeypatch
        self._iso = iso
        self._symbol = symbol
        self._live_setup_id = live_setup_id
        self._hedge_setup_id = hedge_setup_id
        self._trade_generation = trade_generation
        self._timeline = timeline
        self._preview = preview
        self._mode = mode
        self._preview_variant = preview_variant
        self._export_dir = export_dir
        self._last_ingress = "bootstrap"
        self._last_path = "init"
        self._om: Any = None
        self._executor: Any = None
        self._last_tick: dict[str, Any] | None = None
        self._last_reconcile: dict[str, Any] | None = None
        self._trace_order_events: list[str] = []
        self._flat_reconcile: dict[str, Any] | None = None

    def run(self) -> Tg44ReplayResult:
        import sys
        from pathlib import Path as _Path

        dash = _Path(__file__).resolve().parents[2] / "dashboard"
        sys.path.insert(0, str(dash))
        sys.path.insert(0, str(dash / "research_charts" / "scripts"))

        from hlm_p5_fake_exchange_v1 import install_p5_fake_exchange
        from research_charts.hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending
        from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
        from research_charts.hlm_live_real_worker_bridge_v1 import get_engine, process_real_worker_tick
        from research_charts.hlm_live_service_v1 import live_start
        from research_charts.hlm_live_store_v1 import save_preview
        from research_charts.tests.hlm_tg44_replay_oracles_v1 import ReplayEvalContext, evaluate_milestone

        apply_replay_mode_env(self._monkeypatch, self._mode)
        self._om = install_p5_fake_exchange(self._monkeypatch)
        from research_charts import hlm_setup_registry_v1 as reg_mod

        base = self._hedge_setup_id.replace("-live", "")
        reg_mod._save({self._symbol: base})
        for k, v in [
            ("HLM_LIVE_PREVIEW_ENABLED", "1"),
            ("HLM_HEDGE_EXECUTION_ENABLED", "1"),
            ("HLM_AUTONOMOUS_WORKER_ENABLED", "0"),
            ("HLM_LIVE_V1_POLICY", "1"),
        ]:
            self._monkeypatch.setenv(k, v)
        self._monkeypatch.setattr(
            "research_charts.hlm_live_sync_coordinator_v1.start_real_sync_blockers",
            lambda _symbol: [],
        )
        self._monkeypatch.setattr(
            "research_charts.hlm_live_service_v1._workspace_session_or_none",
            lambda: None,
        )
        self._monkeypatch.setattr(
            "research_charts.hlm_private_ws_readiness_v1.assert_ready_for_primary_entry",
            lambda: {"ok": True, "reason": "tg44_replay_fixture"},
        )
        self._monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")

        exec_root = self._iso["real_exec"]
        prev_root = self._iso["preview"]
        prev_root.mkdir(parents=True, exist_ok=True)
        exec_root.mkdir(parents=True, exist_ok=True)

        preview = dict(self._preview)
        preview["symbol"] = self._symbol
        preview["live_setup_id"] = self._live_setup_id
        if self._preview_variant == "post_finalize":
            preview.setdefault("status", "PREVIEW")
            if (preview.get("sync_state") or {}).get("status") != "SYNCED":
                checked = (preview.get("sync_state") or {}).get("checked_at")
                preview["sync_state"] = {
                    "status": "SYNCED",
                    "reasons": [],
                    "missing_sim_drawing_ids": [],
                    "checked_at": checked,
                }
            preview.setdefault("execution_locked", True)
        save_preview(preview, root=prev_root)

        engine = get_engine(symbol=self._symbol, setup_id=self._live_setup_id)
        result = Tg44ReplayResult(mode=self._mode, preview_variant=self._preview_variant)
        milestone_map: dict[str, MilestoneRecord] = {}
        eval_ctx = ReplayEvalContext(
            symbol=self._symbol,
            live_setup_id=self._live_setup_id,
            hedge_setup_id=self._hedge_setup_id,
            session={},
            engine_state=engine.ensure_setup(self._symbol, self._hedge_setup_id),
            om=self._om,
            live_start_outcome=None,
            last_tick=None,
            last_reconcile=None,
            preview_variant=self._preview_variant,
        )

        for ev in self._timeline:
            t0 = time.perf_counter()
            typ = ev["type"]
            if typ == "live_start":
                self._last_ingress = "live_start"
                self._last_path = "live_service.live_start"
                out = live_start(
                    {
                        "symbol": self._symbol,
                        "live_setup_id": self._live_setup_id,
                        "hedge_setup_id": self._hedge_setup_id,
                        "user_confirmed_real_start": True,
                        "correlation_id": ev.get("payload", {}).get("correlation_id") or "tg44-replay-start",
                    }
                )
                result.live_start_outcome = out
                eval_ctx.live_start_outcome = out
                session = load_real_session(self._symbol, self._live_setup_id, root=exec_root) or {}
                session["trade_generation"] = self._trade_generation
                save_real_session(session, root=exec_root)
                eval_ctx.session = session
            elif typ == "ws_ingress":
                src = str(ev.get("source") or "")
                payload = ev["payload"]
                fast = payload["fast"]
                row = (fast.get("data") or [{}])[0]
                self._last_ingress = json.dumps({"source": src, "execId": row.get("execId")}, default=str)
                self._last_path = "HlmWorkerEngine.ingest_ws_message+reconcile"
                engine.ingest_ws_message(fast)
                engine.ingest_ws_message(payload["full"])
                result.ws_ingress_count += 1
                if src == "TG44_TERMINAL_EXECUTION_EXCHANGE_EVIDENCE":
                    result.ws_ingress_terminal_rest += 1
                    self._om.add_simulated_execution(dict(row))
                else:
                    result.ws_ingress_historical += 1
                self._maybe_reconcile_entry(exec_root, row)
                self._sync_mock_positions_from_fills(engine)
                self._run_worker_tick(exec_root)
            elif typ == "worker_tick":
                self._last_ingress = "worker_tick(scheduled)"
                self._last_path = "process_real_worker_tick"
                self._run_worker_tick(exec_root)
                result.worker_tick_count += 1
            elif typ == "milestone":
                mid = ev["payload"]["milestone_id"]
                meta = _MILESTONE_EXPECTED.get(mid, {})
                eval_ctx.session = load_real_session(self._symbol, self._live_setup_id, root=exec_root) or {}
                eval_ctx.engine_state = engine.ensure_setup(self._symbol, self._hedge_setup_id)
                eval_ctx.ws_ingress_total = result.ws_ingress_count
                eval_ctx.ws_ingress_historical = result.ws_ingress_historical
                eval_ctx.ws_ingress_terminal_rest = result.ws_ingress_terminal_rest
                eval_ctx.worker_tick_count = result.worker_tick_count
                eval_ctx.trace_order_events = list(self._trace_order_events)
                eval_ctx.last_tick = self._last_tick
                eval_ctx.last_reconcile = self._last_reconcile
                eval_ctx.flat_reconcile = self._flat_reconcile
                eval_ctx.accounting_recovery_pending = session_accounting_recovery_pending(eval_ctx.session)
                if mid in ("M13", "M14"):
                    self._maybe_run_flat_reconcile(exec_root, eval_ctx)
                verdict, notes, detail = evaluate_milestone(mid, eval_ctx)
                actual = detail
                ms = MilestoneRecord(
                    milestone_id=mid,
                    label=meta.get("label") or ev["payload"].get("label", mid),
                    ingress_event=self._last_ingress,
                    productive_path=self._last_path,
                    expected_state=str(meta.get("expected", "")),
                    actual_state=actual,
                    verdict=verdict,
                    replay_ms=(time.perf_counter() - t0) * 1000.0,
                    notes=notes,
                )
                milestone_map[mid] = ms
                if self._export_dir:
                    self._export_milestone(ms)
            elif typ == "trace_order_event":
                et = str(ev.get("payload", {}).get("event_type") or "trace_order_event")
                self._trace_order_events.append(et)
                self._last_ingress = et
                self._last_path = "trace_order_event(schedule_marker)"

        eval_ctx.session = load_real_session(self._symbol, self._live_setup_id, root=exec_root) or {}
        result.trace_order_events = list(self._trace_order_events)
        for mid in sorted(_MILESTONE_EXPECTED.keys()):
            if mid in milestone_map:
                result.milestones.append(milestone_map[mid])
            else:
                result.milestones.append(
                    MilestoneRecord(
                        milestone_id=mid,
                        label=_MILESTONE_EXPECTED[mid]["label"],
                        ingress_event="MISSING",
                        productive_path="n/a",
                        expected_state=_MILESTONE_EXPECTED[mid]["expected"],
                        actual_state={},
                        verdict="BLOCKED",
                        replay_ms=0.0,
                        notes="milestone marker absent from timeline",
                    )
                )
        return result

    def _executor_lazy(self, exec_root: Path) -> Any:
        if self._executor is not None:
            return self._executor
        from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

        self._executor = HlmLiveRealExecutor(order_manager=self._om)
        return self._executor

    def _run_worker_tick(self, exec_root: Path) -> None:
        from research_charts.hlm_live_real_store_v1 import load_real_session
        from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick

        ex = self._executor_lazy(exec_root)
        sess = load_real_session(self._symbol, self._live_setup_id, root=exec_root) or {}
        long_q = Decimal(str(getattr(self._om, "_long_qty", "0") or "0"))
        short_q = Decimal(str(getattr(self._om, "_short_qty", "0") or "0"))
        open_orders = self._om.fetch_open_orders(self._symbol) if self._om else []
        out = process_real_worker_tick(
            symbol=self._symbol,
            live_setup_id=self._live_setup_id,
            setup_id=self._hedge_setup_id,
            executor=ex,
            observe_only=False,
            open_orders=open_orders,
            confirmed_long_qty=long_q if long_q > 0 else None,
            worker_position_long_qty=long_q,
            worker_position_short_qty=short_q,
        )
        self._last_tick = out if isinstance(out, dict) else {}

    def _maybe_reconcile_entry(self, exec_root: Path, row: dict[str, Any]) -> None:
        from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

        exec_id = str(row.get("execId") or "")
        if exec_id != TG44_ENTRY_EXEC:
            return
        hint = {
            "exec_id": exec_id,
            "exec_time": row.get("execTime"),
            "symbol": self._symbol,
            "live_setup_id": self._live_setup_id,
            "confirmed_long_qty": row.get("execQty"),
        }
        self._last_reconcile = reconcile_owned_session(
            self._symbol,
            self._live_setup_id,
            wake_hint=hint,
            exec_root=exec_root,
        )

    def _sync_mock_positions_from_fills(self, engine: Any) -> None:
        st = engine.ensure_setup(self._symbol, self._hedge_setup_id)
        long_q = Decimal("0")
        short_q = Decimal("0")
        for f in st.fills or []:
            side = str(getattr(f, "side", "") or "").lower()
            qty = Decimal(str(getattr(f, "qty", 0) or 0))
            if side in ("buy", "long"):
                long_q += qty
            else:
                short_q += qty
        self._om._long_qty = str(long_q)
        self._om._short_qty = str(short_q)

    def _maybe_run_flat_reconcile(self, exec_root: Path, ctx: Any) -> None:
        from research_charts.hlm_live_flat_position_reconcile_v1 import reconcile_flat_position_lifecycle_session

        snap = {
            "ok": True,
            "long_qty": float(getattr(self._om, "_long_qty", 0) or 0),
            "short_qty": float(getattr(self._om, "_short_qty", 0) or 0),
            "open_orders_total": 0,
            "positions_ok": True,
            "open_orders_ok": True,
        }
        sess = ctx.session
        if snap["long_qty"] == 0 and snap["short_qty"] == 0:
            out = reconcile_flat_position_lifecycle_session(
                symbol=self._symbol,
                live_setup_id=self._live_setup_id,
                session=dict(sess),
                executor=self._executor_lazy(exec_root),
                exchange_snapshot=snap,
                exec_root=exec_root,
            )
            self._flat_reconcile = out if isinstance(out, dict) else {"result": out}
            ctx.flat_reconcile = self._flat_reconcile

    def _export_milestone(self, ms: MilestoneRecord) -> None:
        assert self._export_dir
        self._export_dir.mkdir(parents=True, exist_ok=True)
        path = self._export_dir / f"milestone_{ms.milestone_id}_export.json"
        path.write_text(
            json.dumps(
                {
                    "milestone_id": ms.milestone_id,
                    "label": ms.label,
                    "ingress_event": ms.ingress_event,
                    "productive_path": ms.productive_path,
                    "expected_state": ms.expected_state,
                    "actual_state": ms.actual_state,
                    "verdict": ms.verdict,
                    "replay_ms": ms.replay_ms,
                    "notes": ms.notes,
                    "mode": self._mode,
                    "preview_variant": self._preview_variant,
                    "historical_tg44_latency": "NOT_MEASURED_IN_REPLAY",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )