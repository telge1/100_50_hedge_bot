"""Research Charts HTTP surface. Auth injected from dashboard app."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse

from .boundary import (
    INDICATOR_CONTRACTS,
    STREAM_CONTRACT,
    SUPPORTED_LAYOUTS,
    SUPPORTED_TIMEFRAMES,
    TRP_ROOT,
)
from .clickhouse_source import SOURCE_NAME
from .collector_control import POLL_INTERVAL_MS, fetch_forming_candle, live_status_for_symbol
from .chart_scanner_pools_v1 import chart_scanner_pool_snapshot
from .chart_scanner_pool_timeline_v1 import chart_scanner_pool_timeline
from .chart_causal_lld_timeline_v1 import chart_causal_lld_timeline
from .chart_live_micro_lld_v2 import SUPPORTED_TIMEFRAMES as LIVE_MICRO_LLD_V2_TFS
from .chart_live_micro_lld_v2 import chart_live_micro_lld_v2
from .chart_live_micro_lld_v2_ch_test import chart_live_micro_lld_v2_ch_test
from .chart_historical_lmv2_pools import (
    HistoricalLmv2PilotError,
    chart_historical_lmv2_pools,
    chart_historical_lmv2_static_timeline,
)
from .live_micro_lld_v2_ch_test.compare_guard import evaluate_compare_guard
from .live_micro_lld_v2_ch_test.errors import (
    AmbiguousRunError,
    ChTestError,
    ConfigNotAvailableError,
    OutOfCoverageError,
)
from .live_micro_lld_v2_ch_test.identity import all_preset_matrix
from .live_micro_lld_v2_ch_test.run_resolve import RunSelector
from .scanner_settings_guard_v1 import (
    READ_ONLY_SCANNER_ENGINE_MSG,
    reject_scanner_engine_settings_keys,
    scanner_pool_engine_payload,
)
from .service import (
    DEFAULT_PANE_TIMEFRAMES,
    candle_objects,
    candle_source_name,
    compute_indicators,
    default_limit,
    known_symbols,
    list_symbols,
    liquidity_location_overlay_bundle,
    load_candles,
    pane_bundle,
    symbol_meta,
)
from .orderbook_profile import (
    MAX_RANGE_SECONDS as OB_PROFILE_MAX_RANGE_SECONDS,
    OrderbookProfileQueryError,
    load_orderbook_profile,
)
from .ob200_levels import load_ob200_levels
from .ob1000_on_demand import (
    Ob1000CapacityError,
    Ob1000CollectorUnavailableError,
    Ob1000DisabledError,
    Ob1000RequestError,
    lease_acquire,
    lease_heartbeat,
    lease_release,
    load_ob1000_levels,
    freshness_from_payload,
)
from .ob_full_lifecycle import (
    FullCollectorStartError,
    IncompatibleFullCollectorError,
    ensure_full_collector_for_depth,
)
from .live_diag import clear_live_diag, record_live_diag, snapshot_live_diag
from .public_trades_profile import (
    VolumeProfileQueryError,
    load_volume_profile,
)
from .orderflow_indicators import load_orderflow
from .orderflow_price_impact_v1 import load_orderflow_price_impact
from .trade_bubbles import load_bubbles_payload
from .volume_profile import MAX_RANGE_SECONDS
from .workspace_session import get_workspace

FEED_MESSAGE = (
    "ClickHouse signal_generator.candles_1m · Live1mCollector "
    "(History + Live-Kerze + Forming-Preis)."
)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"success": False, "error": code, "message": message, "feed_ready": True},
        status_code=status,
    )


POOL_LANDSCAPE_BT_D7_STRATEGY_ID = "pool_landscape_v1_candidate_bt_d7"
SETUP_SCANNER_BT_D23_STRATEGY_ID = "pool_first_setup_scanner_bt_d23"
DYNAMIC_SELECTOR_BT_D26_STRATEGY_ID = "pool_dynamic_selector_bt_d26"
CHRONOLOGICAL_BT_D46_STRATEGY_ID = "chronological_short_backtester_bt_d46"


def _bt_d12_latest_workspace_response(
    symbol: str, *, visible: bool
) -> dict[str, Any] | JSONResponse:
    """Import BT-D12 latest_result.json overlays (no stoch/collector)."""
    from .bt_d12_latest_backtester import STRATEGY_ID as BT_D12_SID, load_latest_result

    sym = str(symbol or "").strip().upper()
    if not sym:
        return _error(400, "symbol_required", "symbol required")
    ws = get_workspace()
    if visible is False:
        return ws.clear_bt_d7_short_research(sym)
    _doc, bundle, summary, errs = load_latest_result(symbol=sym)
    if errs:
        return _error(400, "latest_result_invalid", ",".join(errs))
    if bundle is None or summary is None:
        return _error(404, "latest_result_missing", "latest_result.json not found")
    snap = ws.import_bt_d7_short_research(sym, bundle, summary, visible=bool(visible))
    snap["backtester"]["strategy_id"] = BT_D12_SID
    snap["backtester"]["source"] = "bt_d12_latest_result_v1"
    snap["backtester"]["message"] = (
        f"BT-D12 latest {summary.get('run_id')} — "
        f"{summary.get('signal_count', 0)} Signale, "
        f"{summary.get('filled_trade_count', 0)} Trades"
    )
    return snap


def build_router(*, require_auth: Callable, render_template: Callable) -> APIRouter:
    from . import hlm_dev_runtime_v1 as hlm_dev
    from .hlm_live_gate_v1 import live_preview_enabled
    from .hlm_live_p6_real_gate_v1 import real_execution_armed

    if hlm_dev.sim_mode_enabled():
        hlm_dev.warm_canonical_hlm_imports()
    router = APIRouter()

    @router.get("/live-charts/research", response_class=HTMLResponse)
    async def research_charts_page(request: Request, user: dict = Depends(require_auth)):
        return HTMLResponse(
            render_template(
                "research_charts.html",
                {
                    "request": request,
                    "user": user,
                    "feed_ready": True,
                    "feed_message": FEED_MESSAGE,
                    "layouts": list(SUPPORTED_LAYOUTS),
                    "timeframes": list(SUPPORTED_TIMEFRAMES),
                    "default_panes": list(DEFAULT_PANE_TIMEFRAMES),
                    "indicators": list(INDICATOR_CONTRACTS),
                    "poll_interval_ms": POLL_INTERVAL_MS,
                    "hlm_sim_enabled": hlm_dev.sim_mode_enabled(),
                    "hlm_live_preview_enabled": live_preview_enabled(),
                    "hlm_live_mock_execution_enabled": False,
                    "hlm_live_real_start_allowed": real_execution_armed(),
                },
            )
        )

    @router.get("/live-charts/research-multi")
    async def research_multi_charts_page(user: dict = Depends(require_auth)):
        return RedirectResponse(url="/live-charts/research?view=multi", status_code=307)

    @router.get("/api/research/symbols")
    async def api_research_symbols(user: dict = Depends(require_auth)):
        rows = list_symbols()
        return {
            "success": True,
            "feed_ready": True,
            "source": candle_source_name(),
            "message": FEED_MESSAGE,
            "symbols": rows,
            "poll_interval_ms": POLL_INTERVAL_MS,
        }

    @router.get("/api/research/doge-5m-pd1-viewer-bounds")
    async def api_research_doge_5m_pd1_viewer_bounds(user: dict = Depends(require_auth)):
        from .historical_pool_state_v1 import HistoricalPoolStateError, doge_5m_pd1_viewer_bounds

        try:
            bounds = await asyncio.to_thread(doge_5m_pd1_viewer_bounds)
            return {"success": True, **bounds}
        except HistoricalPoolStateError as exc:
            return _error(422, exc.code, exc.message)

    @router.get("/api/research/multicoin-5m-pd1-viewer-bounds")
    async def api_research_multicoin_5m_pd1_viewer_bounds(
        user: dict = Depends(require_auth),
        symbol: str = Query(..., description="SOLUSDT or BNBUSDT"),
    ):
        from .historical_pool_state_v1 import HistoricalPoolStateError, multicoin_5m_pd1_viewer_bounds

        try:
            bounds = await asyncio.to_thread(multicoin_5m_pd1_viewer_bounds, symbol)
            return {"success": True, **bounds}
        except HistoricalPoolStateError as exc:
            return _error(422, exc.code, exc.message)
        except ValueError as exc:
            return _error(400, "invalid_symbol", str(exc))

    @router.get("/api/research/doge-pd1-on-demand-viewer-bounds")
    async def api_research_doge_pd1_on_demand_viewer_bounds(
        user: dict = Depends(require_auth),
        timeframe: str = Query(..., description="Pool TF: 30m or 1h"),
        pool_detail: int = Query(1, ge=1, le=10),
    ):
        from .historical_pool_state_v1 import HistoricalPoolStateError, doge_pd1_on_demand_viewer_bounds

        try:
            bounds = await asyncio.to_thread(
                doge_pd1_on_demand_viewer_bounds,
                timeframe=str(timeframe).strip(),
                pool_detail=int(pool_detail),
            )
            return {"success": True, **bounds}
        except HistoricalPoolStateError as exc:
            return _error(422, exc.code, exc.message)

    @router.get("/api/research/candles")
    async def api_research_candles(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        timeframe: str = Query("5m"),
        limit: Optional[int] = Query(None, ge=1, le=3000),
        start: Optional[int] = Query(None, alias="from"),
        end: Optional[int] = Query(None, alias="to"),
    ):
        tf = str(timeframe)
        if tf not in SUPPORTED_TIMEFRAMES:
            return _error(400, "invalid_timeframe", f"unsupported timeframe {tf}")
        try:
            payload = await asyncio.to_thread(
                load_candles,
                symbol,
                tf,
                start=start,
                end=end,
                limit=limit or default_limit(tf),
            )
        except KeyError:
            return _error(404, "unknown_symbol", f"no 1m candles for {symbol}")
        except ValueError as exc:
            code = str(exc)
            return _error(400, code, str(exc))
        except Exception as exc:
            return _error(500, "candle_load_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.get("/api/research/volume-profile")
    async def api_research_volume_profile(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        start: int = Query(..., description="UTC unix seconds, inclusive"),
        end: int = Query(..., description="UTC unix seconds, exclusive"),
        rows: str = Query("auto"),
        volume_mode: str = Query("base"),
    ):
        """Visible-range volume profile from public_trades_canonical.

        Value area: POC-expand to 70% of total base volume.
        Dedup: ReplacingMergeTree FINAL on (symbol, trade_id) inside the window.
        """
        sym = str(symbol or "").strip().upper()
        try:
            start_dt = datetime.fromtimestamp(int(start), tz=timezone.utc)
            end_dt = datetime.fromtimestamp(int(end), tz=timezone.utc)
        except (TypeError, ValueError, OSError, OverflowError):
            return _error(400, "invalid_time_range", "start and end must be UTC unix seconds")
        known = True
        if sym != "XAUUSDT":
            try:
                known = sym in known_symbols()
            except Exception:
                known = True
        try:
            payload = await asyncio.to_thread(
                load_volume_profile,
                symbol=sym,
                start=start_dt,
                end=end_dt,
                rows=rows,
                volume_mode=str(volume_mode or "base"),
                known_symbol=known,
            )
        except KeyError:
            return _error(404, "unknown_symbol", f"unknown symbol {sym}")
        except ValueError as exc:
            code = str(exc)
            if code == "time_range_too_large":
                return _error(
                    400,
                    code,
                    f"time range exceeds {MAX_RANGE_SECONDS} seconds (7 days)",
                )
            return _error(400, code, str(exc))
        except VolumeProfileQueryError as exc:
            return _error(exc.status, exc.code, str(exc))
        except Exception as exc:
            return _error(500, "volume_profile_failed", str(exc))
        return payload

    @router.get("/api/research/trade-bubbles")
    async def api_research_trade_bubbles(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        start: int = Query(..., description="UTC unix seconds, inclusive"),
        end: int = Query(..., description="UTC unix seconds, exclusive"),
        as_of: Optional[int] = Query(None, description="Causal cursor UTC unix; default=end"),
        mode: str = Query("all"),
    ):
        """Causal public-trade bubbles for the visible chart window (layer-only).

        Does not start scanner/backtest jobs. Aggregation matches OA public_trade_bubbles.
        """
        sym = str(symbol or "").strip().upper()
        try:
            start_dt = datetime.fromtimestamp(int(start), tz=timezone.utc)
            end_dt = datetime.fromtimestamp(int(end), tz=timezone.utc)
            as_of_dt = (
                datetime.fromtimestamp(int(as_of), tz=timezone.utc)
                if as_of is not None
                else end_dt
            )
        except (TypeError, ValueError, OSError, OverflowError):
            return _error(400, "invalid_time_range", "start/end/as_of must be UTC unix seconds")
        try:
            payload = await asyncio.to_thread(
                load_bubbles_payload,
                symbol=sym,
                start=start_dt,
                end=end_dt,
                as_of=as_of_dt,
                mode=str(mode or "large_medium"),
            )
        except ValueError as exc:
            code = str(exc)
            if code == "time_range_too_large":
                return _error(400, code, "time range exceeds 6 hours")
            return _error(400, code, str(exc))
        except Exception as exc:
            return _error(500, "trade_bubbles_failed", str(exc))
        return payload

    @router.get("/api/research/orderflow")
    async def api_research_orderflow(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        timeframe: str = Query("5m"),
        start: int = Query(..., description="UTC unix seconds, inclusive"),
        end: int = Query(..., description="UTC unix seconds, exclusive"),
        as_of: Optional[int] = Query(None),
        cvd_reset: str = Query("utc_day"),
    ):
        """Delta, print density and CVD from public_trades_canonical FINAL."""
        try:
            start_dt = datetime.fromtimestamp(int(start), tz=timezone.utc)
            end_dt = datetime.fromtimestamp(int(end), tz=timezone.utc)
            as_of_dt = (
                datetime.fromtimestamp(int(as_of), tz=timezone.utc)
                if as_of is not None
                else datetime.now(timezone.utc)
            )
        except (TypeError, ValueError, OSError, OverflowError):
            return _error(400, "invalid_time_range", "start/end/as_of must be UTC unix seconds")
        try:
            payload = await asyncio.to_thread(
                load_orderflow,
                str(symbol or ""),
                str(timeframe or "5m"),
                start_dt,
                end_dt,
                as_of=as_of_dt,
                cvd_reset=str(cvd_reset or "utc_day"),
            )
        except ValueError as exc:
            code = str(exc)
            if code == "time_range_too_large":
                return _error(400, code, "time range exceeds 7 days")
            return _error(400, code, str(exc))
        except Exception as exc:
            return _error(500, "orderflow_failed", str(exc))
        return payload

    @router.get("/api/research/orderflow-price-impact")
    async def api_research_orderflow_price_impact(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        timeframe: str = Query("5m"),
        start: int = Query(..., description="UTC unix seconds, inclusive"),
        end: int = Query(..., description="UTC unix seconds, exclusive"),
        as_of: Optional[int] = Query(None),
        window_minutes: int = Query(15, description="Rolling wall-clock minutes: 5, 15, 30, or 60"),
    ):
        """Orderflow Price Impact for visible range (Single-Chart). Aggregated only."""
        try:
            start_dt = datetime.fromtimestamp(int(start), tz=timezone.utc)
            end_dt = datetime.fromtimestamp(int(end), tz=timezone.utc)
            as_of_dt = (
                datetime.fromtimestamp(int(as_of), tz=timezone.utc)
                if as_of is not None
                else datetime.now(timezone.utc)
            )
        except (TypeError, ValueError, OSError, OverflowError):
            return _error(400, "invalid_time_range", "start/end/as_of must be UTC unix seconds")
        try:
            payload = await asyncio.to_thread(
                load_orderflow_price_impact,
                str(symbol or ""),
                str(timeframe or "5m"),
                start_dt,
                end_dt,
                as_of=as_of_dt,
                window_minutes=int(window_minutes),
            )
        except ValueError as exc:
            code = str(exc)
            if code == "time_range_too_large":
                return _error(400, code, "visible range exceeds 6 hours")
            if code == "no_public_trades":
                return _error(400, code, "symbol has no public trade archive")
            return _error(400, code, str(exc))
        except Exception as exc:
            return _error(500, "orderflow_price_impact_failed", str(exc))
        return payload

    @router.get("/api/research/orderbook-profile")
    async def api_research_orderbook_profile(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        start: int = Query(..., description="UTC unix seconds, inclusive"),
        end: int = Query(..., description="UTC unix seconds, exclusive"),
        at: Optional[int] = Query(
            None,
            description="Causal snapshot time (UTC unix). Default: end-ε (current as-of range end).",
        ),
        mode: str = Query(
            "snapshot_at",
            description=(
                "snapshot_at (default: OB200 multi-walls when archive exists, else features) | "
                "ob200 | features | history"
            ),
        ),
    ):
        """Orderbook walls for Research Charts.

        Default ``snapshot_at``: prefer local OB200 multi-level walls when a raw
        archive exists for the symbol; otherwise dominant Bid/Ask from
        ``orderbook_features_1s_v2``. Force with ``ob200`` / ``features``.
        """
        sym = str(symbol or "").strip().upper()
        try:
            start_dt = datetime.fromtimestamp(int(start), tz=timezone.utc)
            end_dt = datetime.fromtimestamp(int(end), tz=timezone.utc)
        except (TypeError, ValueError, OSError, OverflowError):
            return _error(400, "invalid_time_range", "start and end must be UTC unix seconds")
        if end_dt <= start_dt:
            return _error(400, "invalid_time_range", "end must be after start")
        at_dt = None
        if at is not None:
            try:
                at_dt = datetime.fromtimestamp(int(at), tz=timezone.utc)
            except (TypeError, ValueError, OSError, OverflowError):
                return _error(400, "invalid_at", "at must be UTC unix seconds")
        mode_s = str(mode or "snapshot_at").strip().lower()
        if mode_s not in {"snapshot_at", "history", "visible_range", "ob200", "features"}:
            return _error(
                400,
                "invalid_mode",
                "mode must be snapshot_at, ob200, features, or history",
            )
        known = True
        if sym != "XAUUSDT":
            try:
                known = sym in known_symbols()
            except Exception:
                known = True
        try:
            payload = await asyncio.to_thread(
                load_orderbook_profile,
                symbol=sym,
                start=start_dt,
                end=end_dt,
                at=at_dt,
                mode=mode_s,
                known_symbol=known,
            )
        except KeyError:
            return _error(404, "unknown_symbol", f"unknown symbol {sym}")
        except ValueError as exc:
            code = str(exc)
            if code == "time_range_too_large":
                return _error(
                    400,
                    code,
                    f"time range exceeds {OB_PROFILE_MAX_RANGE_SECONDS} seconds (7 days)",
                )
            return _error(400, code, str(exc))
        except OrderbookProfileQueryError as exc:
            return _error(exc.status, exc.code, str(exc))
        except Exception as exc:
            return _error(500, "orderbook_profile_failed", str(exc))
        return payload

    @router.get("/api/research/ob200-levels")
    async def api_research_ob200_levels(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        at: Optional[int] = Query(
            None,
            description="Causal as-of UTC unix seconds. Default: now (live tip / open segment).",
        ),
    ):
        """Full real OB200 book levels for the depth side-panel (read-only).

        Uses reconstructed raw archive state — never features, volume profile,
        or synthetic levels.
        """
        sym = str(symbol or "").strip().upper()
        at_dt = None
        if at is not None:
            try:
                at_dt = datetime.fromtimestamp(int(at), tz=timezone.utc)
            except (TypeError, ValueError, OSError, OverflowError):
                return _error(400, "invalid_at", "at must be UTC unix seconds")
        known = True
        if sym != "XAUUSDT":
            try:
                known = sym in known_symbols()
            except Exception:
                known = True
        try:
            payload = await asyncio.to_thread(
                load_ob200_levels,
                sym,
                at=at_dt,
                known_symbol=known,
            )
        except KeyError:
            return _error(404, "unknown_symbol", f"unknown symbol {sym}")
        except ValueError as exc:
            code = str(exc)
            if code in {
                "ob200_missing",
                "ob200_invalid_book",
                "ob200_crossed_book",
                "empty_symbol",
            }:
                status = 404 if code == "ob200_missing" else 409
                return _error(status, code, str(exc))
            return _error(400, code, str(exc))
        except Exception as exc:
            return _error(500, "ob200_levels_failed", str(exc))
        return payload

    @router.post("/api/research/ob1000/lease")
    async def api_research_ob1000_lease(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        op = str(body.get("op") or "acquire")
        try:
            if op == "acquire":
                await asyncio.to_thread(ensure_full_collector_for_depth, body.get("depth"))
                payload = await asyncio.to_thread(
                    lease_acquire,
                    symbol=str(body.get("symbol") or ""),
                    session_id=str(body.get("session_id") or user.get("username") or "dashboard"),
                    lease_id=body.get("lease_id"),
                    depth=body.get("depth"),
                )
            elif op == "heartbeat":
                await asyncio.to_thread(ensure_full_collector_for_depth, body.get("depth"))
                payload = await asyncio.to_thread(
                    lease_heartbeat,
                    lease_id=str(body.get("lease_id") or ""),
                    symbol=str(body.get("symbol") or "") or None,
                    depth=body.get("depth"),
                )
            elif op == "release":
                payload = await asyncio.to_thread(
                    lease_release,
                    lease_id=str(body.get("lease_id") or ""),
                    depth=body.get("depth"),
                )
            else:
                return _error(400, "invalid_op", f"unknown op {op}")
        except Ob1000DisabledError:
            return _error(503, "disabled", "on-demand OB1000 disabled")
        except IncompatibleFullCollectorError:
            return _error(503, "collector_not_full_capable", "running collector has no FULL book")
        except FullCollectorStartError as exc:
            return _error(503, "collector_start_failed", str(exc))
        except Ob1000CollectorUnavailableError:
            return _error(503, "collector_unavailable", "collector socket unavailable")
        except Ob1000CapacityError:
            return _error(429, "capacity_reached", "on-demand OB1000 capacity reached")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Ob1000RequestError as exc:
            return _error(409, exc.code, str(exc))
        except Exception as exc:
            return _error(500, "ob1000_lease_failed", str(exc))
        return payload

    @router.get("/api/research/ob1000-levels")
    async def api_research_ob1000_levels(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        lease_id: str | None = Query(default=None),
        depth: int | None = Query(default=None),
    ):
        sym = str(symbol or "").strip().upper()
        try:
            await asyncio.to_thread(ensure_full_collector_for_depth, depth)
            payload = await asyncio.to_thread(load_ob1000_levels, sym, lease_id=lease_id, depth=depth)
            payload = freshness_from_payload(payload)
        except Ob1000DisabledError:
            return _error(503, "disabled", "on-demand OB1000 disabled")
        except IncompatibleFullCollectorError:
            return _error(503, "collector_not_full_capable", "running collector has no FULL book")
        except FullCollectorStartError as exc:
            return _error(503, "collector_start_failed", str(exc))
        except Ob1000CollectorUnavailableError:
            return _error(503, "collector_unavailable", "collector socket unavailable")
        except Ob1000CapacityError:
            return _error(429, "capacity_reached", "on-demand OB1000 capacity reached")
        except KeyError:
            return _error(404, "unknown_symbol", f"unknown symbol {sym}")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Ob1000RequestError as exc:
            return _error(409, exc.code, str(exc))
        except Exception as exc:
            return _error(500, "ob1000_levels_failed", str(exc))
        return payload

    @router.post("/api/research/pane")
    async def api_research_pane(
        request: Request,
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        tf = str(body.get("timeframe") or "5m")
        if tf not in SUPPORTED_TIMEFRAMES:
            return _error(400, "invalid_timeframe", f"unsupported timeframe {tf}")
        diag_hdr = request.headers.get("x-mc-load-diag", "").strip() == "1"
        try:
            t0 = time.perf_counter() if diag_hdr else None
            payload = await asyncio.to_thread(
                pane_bundle,
                str(body.get("symbol") or ""),
                tf,
                start=body.get("from"),
                end=body.get("to"),
                limit=body.get("limit"),
                ema=body.get("ema"),
                stochastic=body.get("stochastic"),
                open_interest=body.get("open_interest"),
                liquidity=body.get("liquidity"),
                allow_stale=bool(body.get("allow_stale")),
                liquidity_location_as_of=body.get("liquidity_location_as_of"),
            )
            if diag_hdr and t0 is not None and isinstance(payload, dict):
                payload["_diag"] = {
                    "pane_bundle_wall_ms": round((time.perf_counter() - t0) * 1000, 2),
                    "measured_scope": "pane_bundle_total_including_ch_lld",
                }
        except KeyError:
            return _error(404, "unknown_symbol", "no 1m candles for symbol")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "pane_load_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.post("/api/research/scanner-pools-common")
    async def api_research_scanner_pools_common(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """15m scanner pools from COMMON causal source (read-only, no workspace LLD)."""
        tf = str(body.get("timeframe") or "15m")
        if tf != "15m":
            return _error(400, "invalid_timeframe", "scanner common pools are 15m only")
        decision_close = body.get("decision_close")
        if not decision_close:
            return _error(400, "decision_close_required", "decision_close (ISO) is required")
        render_end = body.get("render_end")
        try:
            render_end_unix = int(render_end) if render_end is not None else None
        except (TypeError, ValueError):
            return _error(400, "invalid_render_end", "render_end must be unix seconds")
        try:
            payload = await asyncio.to_thread(
                chart_scanner_pool_snapshot,
                str(body.get("symbol") or ""),
                str(decision_close),
                timeframe=tf,
                render_end_unix=render_end_unix,
            )
        except KeyError:
            return _error(404, "unknown_symbol", "no candles for symbol")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "scanner_pools_common_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.post("/api/research/scanner-pools-common-timeline")
    async def api_research_scanner_pools_common_timeline(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Historical COMMON pool lifecycle zones for a 15m decision-close window."""
        tf = str(body.get("timeframe") or "15m")
        if tf != "15m":
            return _error(400, "invalid_timeframe", "scanner common timeline is 15m only")
        from_close = body.get("from_close")
        to_close = body.get("to_close")
        if not from_close or not to_close:
            return _error(
                400,
                "from_to_required",
                "from_close and to_close (ISO) are required",
            )
        try:
            payload = await asyncio.to_thread(
                chart_scanner_pool_timeline,
                str(body.get("symbol") or ""),
                str(from_close),
                str(to_close),
                timeframe=tf,
            )
        except KeyError:
            return _error(404, "unknown_symbol", "no candles for symbol")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "scanner_pools_common_timeline_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.post("/api/research/causal-lld-timeline")
    async def api_research_causal_lld_timeline(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Dense causal LLD landscape (ui_selected membership, prefix-safe)."""
        tf = str(body.get("timeframe") or "15m")
        if tf != "15m":
            return _error(400, "invalid_timeframe", "causal lld landscape is 15m only")
        from_close = body.get("from_close")
        to_close = body.get("to_close")
        if not from_close or not to_close:
            return _error(
                400,
                "from_to_required",
                "from_close and to_close (ISO) are required",
            )
        try:
            payload = await asyncio.to_thread(
                chart_causal_lld_timeline,
                str(body.get("symbol") or ""),
                str(from_close),
                str(to_close),
                timeframe=tf,
            )
        except KeyError:
            return _error(404, "unknown_symbol", "no candles for symbol")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "causal_lld_timeline_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.post("/api/research/live-micro-lld-v2")
    async def api_research_live_micro_lld_v2(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Pine pool_ralf Live Micro LLD V2 (research-only, per-TF native)."""
        tf = str(body.get("timeframe") or "15m")
        if tf not in LIVE_MICRO_LLD_V2_TFS:
            return _error(
                400,
                "invalid_timeframe",
                f"live micro lld v2 supports {sorted(LIVE_MICRO_LLD_V2_TFS)}",
            )
        from_close = body.get("from_close")
        to_close = body.get("to_close")
        if not from_close or not to_close:
            return _error(
                400,
                "from_to_required",
                "from_close and to_close (ISO) are required",
            )
        pool_detail = int(body.get("pool_detail") or 5)
        if pool_detail < 1 or pool_detail > 10:
            return _error(400, "invalid_pool_detail", "pool_detail must be 1..10")
        pool_types = body.get("pool_types")
        strength_classes = body.get("strength_classes")
        try:
            payload = await asyncio.to_thread(
                chart_live_micro_lld_v2,
                str(body.get("symbol") or ""),
                str(from_close),
                str(to_close),
                timeframe=tf,
                pool_detail=pool_detail,
                pool_types=pool_types if isinstance(pool_types, list) else None,
                strength_classes=strength_classes if isinstance(strength_classes, list) else None,
                include_remaining=bool(body.get("include_remaining")),
            )
        except KeyError:
            return _error(404, "unknown_symbol", "no candles for symbol")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "live_micro_lld_v2_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.post("/api/research/historical-lmv2/decision-snapshot")
    async def api_research_historical_lmv2_decision_snapshot(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Read-only frozen V2 snapshot for chart parity (no engine recompute)."""
        from .historical_lmv2.decision_snapshot import load_decision_snapshot
        from .historical_lmv2.errors import (
            FrozenInputMismatchError,
            HistoricalLmV2Error,
            ManifestGateError,
            RequestFrozenMismatchError,
            SnapshotMissingError,
            SnapshotValidationError,
            UnknownCatalogError,
        )

        catalog_id = str(body.get("catalog_id") or "").strip()
        symbol = str(body.get("symbol") or "").strip().upper()
        timeframe = str(body.get("timeframe") or "15m").strip()
        try:
            pool_detail = int(body.get("pool_detail") or 10)
        except (TypeError, ValueError):
            return _error(400, "invalid_pool_detail", "pool_detail must be int")
        decision_close = body.get("decision_close")
        expected_frozen = str(body.get("expected_frozen_input_id") or "").strip()
        if not catalog_id or not symbol or not decision_close or not expected_frozen:
            return _error(
                400,
                "missing_fields",
                "catalog_id, symbol, decision_close, expected_frozen_input_id required",
            )
        try:
            payload = await asyncio.to_thread(
                load_decision_snapshot,
                catalog_id=catalog_id,
                symbol=symbol,
                timeframe=timeframe,
                pool_detail=pool_detail,
                decision_close=str(decision_close),
                expected_frozen_input_id=expected_frozen,
            )
        except UnknownCatalogError as exc:
            return _error(404, "unknown_catalog", str(exc))
        except RequestFrozenMismatchError as exc:
            return _error(409, "frozen_input_mismatch", str(exc))
        except FrozenInputMismatchError as exc:
            return _error(409, "snapshot_frozen_mismatch", str(exc))
        except ManifestGateError as exc:
            return _error(422, "manifest_gate", str(exc))
        except SnapshotMissingError as exc:
            return _error(404, "snapshot_missing", str(exc))
        except SnapshotValidationError as exc:
            return _error(422, "snapshot_validation", str(exc))
        except HistoricalLmV2Error as exc:
            return _error(422, "historical_lmv2_error", str(exc))
        except Exception as exc:
            return _error(500, "decision_snapshot_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.get("/live-charts/historical-lmv2-parity-demo", response_class=HTMLResponse)
    async def historical_lmv2_parity_demo_page(
        request: Request,
        user: dict = Depends(require_auth),
    ):
        """Isolated Phase-1 visualization (Trade #4); not linked from main nav."""
        return HTMLResponse(
            render_template(
                "historical_lmv2_parity_demo.html",
                {"request": request, "user": user},
            )
        )

    @router.post("/api/research/live-micro-lld-v2-ch-test")
    async def api_research_live_micro_lld_v2_ch_test(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Read-only CH test pools (no engine run, no CH writes)."""
        from_close = body.get("from_close")
        to_close = body.get("to_close")
        if not from_close or not to_close:
            return _error(
                400,
                "from_to_required",
                "from_close and to_close (ISO) are required",
            )
        pool_detail = int(body.get("pool_detail") or 10)
        run_id = body.get("run_id")
        pool_types = body.get("pool_types")
        strength_classes = body.get("strength_classes")
        try:
            payload = await asyncio.to_thread(
                chart_live_micro_lld_v2_ch_test,
                str(body.get("symbol") or ""),
                str(from_close),
                str(to_close),
                timeframe=str(body.get("timeframe") or "5m"),
                run_id=str(run_id) if run_id else None,
                pool_detail=pool_detail,
                pool_types=pool_types if isinstance(pool_types, list) else None,
                strength_classes=strength_classes if isinstance(strength_classes, list) else None,
            )
        except OutOfCoverageError as exc:
            return JSONResponse(
                {
                    "success": False,
                    "error": exc.code,
                    "message": str(exc),
                    "coverage": exc.details,
                    "feed_ready": True,
                },
                status_code=422,
            )
        except ConfigNotAvailableError as exc:
            return JSONResponse(
                {
                    "success": False,
                    "error": exc.code,
                    "message": str(exc),
                    "details": exc.details,
                    "feed_ready": True,
                },
                status_code=404,
            )
        except AmbiguousRunError as exc:
            return JSONResponse(
                {
                    "success": False,
                    "error": exc.code,
                    "message": str(exc),
                    "details": exc.details,
                    "feed_ready": True,
                },
                status_code=409,
            )
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "live_micro_lld_v2_ch_test_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.post("/api/research/historical-lld-v2-pools")
    async def api_research_historical_lld_v2_pools(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Phase 5I day pilot: read-only historical ACTIVE/Remaining from CH (96 closes max)."""
        from_close = body.get("from_close")
        to_close = body.get("to_close")
        if not from_close or not to_close:
            return _error(400, "from_to_required", "from_close and to_close (ISO) are required")
        try:
            payload = await asyncio.to_thread(
                chart_historical_lmv2_pools,
                str(body.get("symbol") or "DOGEUSDT"),
                str(from_close),
                str(to_close),
                timeframe=str(body.get("timeframe") or "15m"),
                pool_detail=int(body.get("pool_detail") or 10),
                as_of_close=body.get("as_of_close"),
                include_active=bool(body.get("include_active", True)),
                include_remaining=bool(body.get("include_remaining", False)),
                price_min=float(body["price_min"]) if body.get("price_min") is not None else None,
                price_max=float(body["price_max"]) if body.get("price_max") is not None else None,
                remaining_limit=int(body.get("remaining_limit") or 6500),
            )
        except HistoricalLmv2PilotError as exc:
            return JSONResponse(
                {
                    "success": False,
                    "error": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "feed_ready": True,
                },
                status_code=422,
            )
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "historical_lld_v2_pools_failed", str(exc))

    @router.post("/api/research/historical-lld-v2-static-timeline")
    async def api_research_historical_lmv2_static_timeline(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Phase 5M: full-window SSOT timeline (no per-chunk zone clip / viewport merge)."""
        try:
            payload = await asyncio.to_thread(
                chart_historical_lmv2_static_timeline,
                str(body.get("symbol") or "DOGEUSDT"),
                body.get("from_close"),
                body.get("to_close"),
                timeframe=str(body.get("timeframe") or "15m"),
                pool_detail=int(body.get("pool_detail") or 10),
                include_active=bool(body.get("include_active", True)),
            )
        except HistoricalLmv2PilotError as exc:
            return JSONResponse(
                {
                    "success": False,
                    "error": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "feed_ready": True,
                },
                status_code=422,
            )
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "historical_lmv2_static_timeline_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.get("/api/research/live-micro-lld-v2-preset-matrix")
    async def api_research_live_micro_lld_v2_preset_matrix(
        user: dict = Depends(require_auth),
    ):
        return {"success": True, "presets": all_preset_matrix()}

    @router.get("/api/research/live-micro-lld-v2-ch-test/runs")
    async def api_research_live_micro_lld_v2_ch_test_runs(
        user: dict = Depends(require_auth),
        symbol: str = Query("TUTUSDT"),
        timeframe: str = Query("5m"),
        pool_detail: int = Query(10),
    ):
        rows = await asyncio.to_thread(
            RunSelector().list_runs,
            str(symbol),
            str(timeframe),
            int(pool_detail),
        )
        return {"success": True, "runs": rows}

    @router.post("/api/research/live-micro-lld-v2-compare-guard")
    async def api_research_live_micro_lld_v2_compare_guard(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from_close = body.get("from_close")
        to_close = body.get("to_close")
        if not from_close or not to_close:
            return _error(400, "from_to_required", "from_close and to_close required")
        try:
            verdict = await asyncio.to_thread(
                evaluate_compare_guard,
                symbol=str(body.get("symbol") or "TUTUSDT"),
                timeframe=str(body.get("timeframe") or "5m"),
                pool_detail=int(body.get("pool_detail") or 10),
                from_close=str(from_close),
                to_close=str(to_close),
                run_id=str(body.get("run_id")) if body.get("run_id") else None,
            )
        except Exception as exc:
            return _error(500, "compare_guard_failed", str(exc))
        return {"success": True, **verdict}

    @router.post("/api/research/liquidity-location")
    async def api_research_liquidity_location(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Slim LLD overlay for Market Profile (no candle duplication).

        Same auth and LLD engine as /api/research/pane; response omits candles
        and unused research series. Read-only.
        """
        tf = str(body.get("timeframe") or "5m")
        if tf not in SUPPORTED_TIMEFRAMES:
            return _error(400, "invalid_timeframe", f"unsupported timeframe {tf}")
        try:
            payload = await asyncio.to_thread(
                liquidity_location_overlay_bundle,
                str(body.get("symbol") or ""),
                tf,
                start=body.get("from"),
                end=body.get("to"),
                limit=body.get("limit"),
                liquidity=body.get("liquidity"),
                allow_stale=bool(body.get("allow_stale")),
                liquidity_location_as_of=body.get("liquidity_location_as_of"),
            )
        except KeyError:
            return _error(404, "unknown_symbol", "no 1m candles for symbol")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "lld_overlay_load_failed", str(exc))
        return {"success": True, "message": FEED_MESSAGE, **payload}

    @router.get("/api/research/live-status")
    async def api_research_live_status(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        ensure: bool = Query(False),
    ):
        meta = symbol_meta(symbol)
        history = bool(meta)
        last_closed = int(meta["last_time"]) if meta else None
        payload = await asyncio.to_thread(
            live_status_for_symbol,
            symbol,
            history_available=history,
            last_closed_time=last_closed,
            ensure=ensure,
        )
        payload["success"] = True
        payload["feed_ready"] = True
        payload["source"] = candle_source_name()
        return payload

    @router.get("/api/research/forming-bar")
    async def api_research_forming_bar(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
    ):
        bar = await asyncio.to_thread(fetch_forming_candle, symbol)
        return {
            "success": True,
            "symbol": str(symbol or "").strip().upper(),
            "forming": bar,
        }

    @router.post("/api/research/live-diag")
    async def api_research_live_diag_post(
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Client-side live-price apply diagnostics (no auth — must work when session dies)."""
        return record_live_diag(body if isinstance(body, dict) else {})

    @router.get("/api/research/live-diag")
    async def api_research_live_diag_get(
        request: Request,
        limit: int = Query(80, ge=1, le=400),
    ):
        # Allow unauthenticated local/ops reads; remote still requires login.
        host = (request.client.host if request.client else "") or ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            require_auth(request)
        return snapshot_live_diag(limit=limit)

    @router.post("/api/research/live-diag/clear")
    async def api_research_live_diag_clear(user: dict = Depends(require_auth)):
        clear_live_diag()
        return {"success": True, "cleared": True}

    @router.get("/api/research/indicators")
    async def api_research_indicators_get(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        timeframe: str = Query("5m"),
        limit: Optional[int] = Query(None, ge=1, le=3000),
        start: Optional[int] = Query(None, alias="from"),
        end: Optional[int] = Query(None, alias="to"),
        ema: bool = Query(False),
        stochastic: bool = Query(False),
        open_interest: bool = Query(False),
        liquidity: bool = Query(False),
        k_length: int = Query(14),
        k_smoothing: int = Query(3),
        d_smoothing: int = Query(3),
        highest_len: int = Query(2),
        lowest_len: int = Query(2),
        amount: int = Query(300),
    ):
        try:
            payload = await asyncio.to_thread(
                compute_indicators,
                symbol,
                timeframe,
                start=start,
                end=end,
                limit=limit,
                ema={"enabled": ema},
                stochastic={
                    "enabled": stochastic,
                    "k_length": k_length,
                    "k_smoothing": k_smoothing,
                    "d_smoothing": d_smoothing,
                },
                open_interest={"enabled": open_interest},
                liquidity={
                    "enabled": liquidity,
                    "highest_len": highest_len,
                    "lowest_len": lowest_len,
                    "amount": amount,
                },
            )
        except KeyError:
            return _error(404, "unknown_symbol", f"no 1m candles for {symbol}")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "indicator_failed", str(exc))
        return payload

    @router.post("/api/research/indicators")
    async def api_research_indicators_post(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        try:
            payload = await asyncio.to_thread(
                compute_indicators,
                str(body.get("symbol") or ""),
                str(body.get("timeframe") or "5m"),
                start=body.get("from"),
                end=body.get("to"),
                limit=body.get("limit"),
                ema=body.get("ema"),
                stochastic=body.get("stochastic"),
                open_interest=body.get("open_interest"),
                liquidity=body.get("liquidity"),
                times=body.get("times"),
            )
        except KeyError:
            return _error(404, "unknown_symbol", "no 1m candles for symbol")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        except Exception as exc:
            return _error(500, "indicator_failed", str(exc))
        return payload

    @router.get("/api/research/stream")
    async def api_research_stream(user: dict = Depends(require_auth)):
        return {
            "success": True,
            "feed_ready": False,
            **STREAM_CONTRACT,
            "note": (
                "Phase 3 live delivery is incremental candle polling (5s) from "
                "ClickHouse. SSE may replace polling later. No Research Bybit WS."
            ),
            "poll_interval_ms": POLL_INTERVAL_MS,
        }

    @router.get("/api/research/meta")
    async def api_research_meta(user: dict = Depends(require_auth)):
        return {
            "success": True,
            "feed_ready": True,
            "layouts": list(SUPPORTED_LAYOUTS),
            "timeframes": list(SUPPORTED_TIMEFRAMES),
            "default_panes": list(DEFAULT_PANE_TIMEFRAMES),
            "trp_root": str(TRP_ROOT),
            "engine_boundary": "python",
            "source": candle_source_name(),
            "canonical_source": SOURCE_NAME,
            "realtime": True,
            "realtime_mode": "forming_1m_poll",
            "poll_interval_ms": POLL_INTERVAL_MS,
            "forming_poll_ms": 250,
        }

    @router.get("/api/research/workspace")
    async def api_research_workspace(user: dict = Depends(require_auth)):
        return get_workspace().snapshot()

    @router.get("/api/research/layer-audit")
    async def api_research_layer_audit(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        return {"success": True, **get_workspace().audit_chart_layers(symbol)}

    @router.get("/api/research/scanner-pool-engine")
    async def api_research_scanner_pool_engine(user: dict = Depends(require_auth)):
        """Frozen COMMON scanner pool engine (read-only; not workspace LLD)."""
        return {"success": True, **scanner_pool_engine_payload()}

    @router.get("/api/research/settings/defaults")
    async def api_research_settings_defaults(user: dict = Depends(require_auth)):
        return {"success": True, **get_workspace().settings_defaults()}

    @router.put("/api/research/settings")
    async def api_research_settings_put(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        try:
            reject_scanner_engine_settings_keys(body)
            return get_workspace().apply_settings(
                ema=body.get("ema"),
                stochastic=body.get("stochastic"),
                open_interest=body.get("open_interest"),
                liquidity=body.get("liquidity"),
                volume_profile=body.get("volume_profile"),
                orderbook_profile=body.get("orderbook_profile"),
                orderbook_levels=body.get("orderbook_levels"),
            )
        except ValueError as exc:
            code = "scanner_engine_read_only" if str(exc) == READ_ONLY_SCANNER_ENGINE_MSG else "invalid_settings"
            return _error(400, code, str(exc))

    @router.post("/api/research/indicator-enabled")
    async def api_research_indicator_enabled(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        try:
            reject_scanner_engine_settings_keys(body)
            return get_workspace().set_indicator_enabled(
                str(body.get("name") or ""), bool(body.get("enabled"))
            )
        except ValueError as exc:
            return _error(400, "invalid_indicator", str(exc))

    @router.post("/api/research/overlay-test")
    async def api_research_overlay_test(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_overlay_test(
            bool(body.get("enabled")), str(body.get("symbol") or "").upper()
        )

    @router.post("/api/research/ema59-pilot-overlay")
    async def api_research_ema59_pilot_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_ema59_pilot_overlay(
            bool(body.get("enabled")), str(body.get("symbol") or "DOGEUSDT").upper()
        )

    @router.post("/api/research/ema59-p11-archive-overlay")
    async def api_research_ema59_p11_archive_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_ema59_p11_archive_overlay(
            bool(body.get("enabled")), str(body.get("symbol") or "DOGEUSDT").upper()
        )

    @router.post("/api/research/current-backtest")
    async def api_research_current_backtest(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        backtest_id = body.get("backtest_id")
        if backtest_id is not None and str(backtest_id).strip() == "":
            backtest_id = None
        return get_workspace().set_ema59_current_backtest(
            backtest_id,
            str(body.get("symbol") or "DOGEUSDT").upper(),
        )

    @router.post("/api/research/legacy-mode")
    async def api_research_legacy_mode(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        snap = get_workspace().set_research_legacy_mode(bool(body.get("enabled")))
        return snap

    @router.post("/api/research/ema59-6m-band-overlay")
    async def api_research_ema59_6m_band_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_ema59_6m_band_overlay(
            bool(body.get("enabled")), str(body.get("symbol") or "DOGEUSDT").upper()
        )

    @router.get("/api/research/ema59-6m-band-overlay/meta")
    async def api_research_ema59_6m_band_meta(
        user: dict = Depends(require_auth),
    ):
        from .ema59_6m_band_overlay_v1 import build_summary

        return {"success": True, **build_summary()}

    @router.post("/api/research/ema59-p17-landscape-overlay")
    async def api_research_ema59_p17_landscape_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_ema59_p17_landscape_overlay(
            bool(body.get("enabled")), str(body.get("symbol") or "DOGEUSDT").upper()
        )

    @router.post("/api/research/p17-ab-diagnostic-overlay")
    async def api_research_p17_ab_diagnostic_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_p17_ab_diagnostic_overlay(
            bool(body.get("enabled")),
            str(body.get("symbol") or "DOGEUSDT").upper(),
            filter_mode=str(body.get("filter_mode") or "first_only"),
        )

    @router.post("/api/research/p17aq-executed-overlay")
    async def api_research_p17aq_executed_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_p17aq_executed_overlay(
            bool(body.get("enabled")),
            str(body.get("symbol") or "DOGEUSDT").upper(),
        )

    @router.post("/api/research/p17aq-august-diagnostic-overlay")
    async def api_research_p17aq_august_diagnostic_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_p17aq_august_diagnostic_overlay(
            bool(body.get("enabled")),
            str(body.get("symbol") or "DOGEUSDT").upper(),
        )

    @router.post("/api/research/p17-ag-restored-overlay")
    async def api_research_p17_ag_restored_overlay(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_p17_ag_restored_overlay(
            bool(body.get("enabled")),
            str(body.get("symbol") or "DOGEUSDT").upper(),
        )

    @router.get("/api/research/ema59-p17-landscape-overlay/meta")
    async def api_research_ema59_p17_landscape_meta(
        user: dict = Depends(require_auth),
    ):
        from .ema59_p17_landscape_long_overlay_v1 import artifacts_available, load_chart_payload, build_summary

        payload = load_chart_payload() or {}
        return {"success": True, "artifacts": artifacts_available(), "summary": build_summary(payload) if payload else {}}

    @router.post("/api/research/ema59-6m-watch-diagnostic")
    async def api_research_ema59_6m_watch_diagnostic(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        raw_idx = body.get("cross_index")
        cross_index: int | None
        if raw_idx is None or raw_idx == "":
            cross_index = None
        else:
            cross_index = int(raw_idx)
        return get_workspace().set_ema59_p9b_watch_diagnostic(
            cross_index,
            str(body.get("symbol") or "DOGEUSDT").upper(),
        )

    @router.post("/api/research/backtester/bt-d12/load-latest")
    async def api_research_backtester_bt_d12_load_latest(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        symbol = str(body.get("symbol") or "").strip().upper()
        visible = body.get("visible")
        if visible is None:
            visible = True
        return _bt_d12_latest_workspace_response(symbol, visible=bool(visible))

    @router.get("/api/research/backtester/bt-d23-setup-scanner/runs")
    async def api_research_backtester_bt_d23_setup_scanner_runs(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .bt_d23_setup_scanner_backtester import discover_setup_scanner_runs

        sym = str(symbol or "").strip().upper()
        runs = [r for r in discover_setup_scanner_runs() if r.get("symbol") == sym]
        return {
            "success": True,
            "symbol": sym,
            "runs": runs,
            "payload_kind": "bt_d23_setup_scanner_chart_integration_v1",
        }

    @router.post("/api/research/backtester/bt-d23-setup-scanner/load")
    async def api_research_backtester_bt_d23_setup_scanner_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .bt_d23_setup_scanner_backtester import (
            STRATEGY_ID as BT_D23_SID,
            build_summary,
            load_setups_document,
        )

        symbol = str(body.get("symbol") or "").strip().upper()
        run_id = str(body.get("run_id") or "bt_d23_pilot_sep11_24h_v1").strip()
        visible = body.get("visible")
        if visible is None:
            visible = True
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        ws = get_workspace()
        if visible is False:
            return ws.clear_bt_d23_setup_scanner(symbol)
        doc, errs = load_setups_document(run_id)
        if errs:
            return _error(400, "setup_scanner_invalid", ",".join(errs))
        if doc is None:
            return _error(404, "setup_scanner_not_found", "setups.json not found")
        summary = build_summary(doc, run_id)
        snap = ws.load_bt_d23_setup_scanner_catalog(
            symbol, doc, summary, run_id=run_id, visible=True
        )
        snap["backtester"]["strategy_id"] = BT_D23_SID
        return snap

    @router.post("/api/research/backtester/bt-d23-setup-scanner/sync-viewport")
    async def api_research_backtester_bt_d23_setup_scanner_sync_viewport(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        symbol = str(body.get("symbol") or "").strip().upper()
        try:
            v0 = int(body.get("view_start_unix"))
            v1 = int(body.get("view_end_unix"))
        except (TypeError, ValueError):
            return _error(400, "viewport_required", "view_start_unix and view_end_unix required")
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        if v1 <= v0:
            return _error(400, "viewport_invalid", "invalid viewport range")
        ws = get_workspace()
        return ws.sync_bt_d23_setup_scanner_viewport(
            symbol, view_start_unix=v0, view_end_unix=v1
        )

    @router.get("/api/research/backtester/bt-d26-dynamic-selector/runs")
    async def api_research_backtester_bt_d26_dynamic_selector_runs(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .bt_d26_dynamic_selector_backtester import discover_dynamic_selector_runs

        sym = str(symbol or "").strip().upper()
        runs = [r for r in discover_dynamic_selector_runs() if r.get("symbol") == sym]
        return {
            "success": True,
            "symbol": sym,
            "runs": runs,
            "payload_kind": "bt_d26_dynamic_selector_chart_integration_v1",
        }

    @router.post("/api/research/backtester/bt-d26-dynamic-selector/load")
    async def api_research_backtester_bt_d26_dynamic_selector_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .bt_d26_dynamic_selector_backtester import (
            STRATEGY_ID as BT_D26_SID,
            build_summary,
            load_setups_document,
            reference_setup_at_decision,
        )

        symbol = str(body.get("symbol") or "").strip().upper()
        run_id = str(
            body.get("run_id") or "bt_d26_dynamic_referenz_sep11_24h_v1"
        ).strip()
        visible = body.get("visible")
        if visible is None:
            visible = True
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        ws = get_workspace()
        if visible is False:
            return ws.clear_bt_d26_dynamic_selector(symbol)
        doc, errs = load_setups_document(run_id)
        if errs:
            return _error(400, "dynamic_selector_invalid", ",".join(errs))
        if doc is None:
            return _error(404, "dynamic_selector_not_found", "setups.json not found")
        summary = build_summary(doc, run_id)
        display_mode = str(body.get("display_mode") or "current_candidate").strip()
        snap = ws.load_bt_d26_dynamic_selector_catalog(
            symbol,
            doc,
            summary,
            run_id=run_id,
            visible=True,
            display_mode=display_mode,
        )
        snap["backtester"]["strategy_id"] = BT_D26_SID
        ref_ts = str(body.get("validate_decision_utc") or "").strip()
        if ref_ts:
            ref = reference_setup_at_decision(doc, ref_ts)
            if ref:
                snap["validation_reference"] = {
                    "decision_utc": ref_ts,
                    "planned_entry": ref.get("planned_entry"),
                    "planned_sl": ref.get("planned_sl"),
                    "planned_tp": ref.get("planned_tp"),
                    "pool_lower": ref.get("pool_lower"),
                    "pool_upper": ref.get("pool_upper"),
                }
        return snap

    @router.post("/api/research/backtester/bt-d26-dynamic-selector/sync-viewport")
    async def api_research_backtester_bt_d26_dynamic_selector_sync_viewport(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        symbol = str(body.get("symbol") or "").strip().upper()
        try:
            v0 = int(body.get("view_start_unix"))
            v1 = int(body.get("view_end_unix"))
        except (TypeError, ValueError):
            return _error(400, "viewport_required", "view_start_unix and view_end_unix required")
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        if v1 <= v0:
            return _error(400, "viewport_invalid", "invalid viewport range")
        ws = get_workspace()
        display_mode = str(body.get("display_mode") or "").strip() or None
        as_of_raw = body.get("as_of_unix")
        as_of_unix = int(as_of_raw) if as_of_raw is not None else None
        return ws.sync_bt_d26_dynamic_selector_viewport(
            symbol,
            view_start_unix=v0,
            view_end_unix=v1,
            display_mode=display_mode,
            as_of_unix=as_of_unix,
        )

    @router.get("/api/research/backtester/bt-d46-chronological/meta")
    async def api_research_backtester_bt_d46_chronological_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .bt_d46_chronological_backtester import (
            build_summary,
            load_overlay_document,
            validate_overlay_document,
        )

        sym = str(symbol or "").strip().upper()
        doc, errs = load_overlay_document()
        if errs:
            return _error(404, "overlay_missing", ",".join(errs))
        if doc is None:
            return _error(404, "overlay_missing", "overlay not found")
        val = validate_overlay_document(doc)
        if str(doc.get("symbol") or "").upper() != sym:
            val.append("symbol_mismatch")
        summary = build_summary(doc)
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": "bt_d46_chronological_chart_integration_v1",
        }

    @router.post("/api/research/backtester/bt-d46-chronological/load")
    async def api_research_backtester_bt_d46_chronological_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .bt_d46_chronological_backtester import (
            STRATEGY_ID as BT_D46_SID,
            build_summary,
            load_overlay_document,
            load_positions_audit,
            validate_overlay_document,
        )

        symbol = str(body.get("symbol") or "").strip().upper()
        visible = body.get("visible")
        if visible is None:
            visible = True
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        ws = get_workspace()
        if visible is False:
            return ws.clear_bt_d46_chronological_backtester(symbol)
        doc, errs = load_overlay_document()
        if errs:
            return _error(400, "overlay_invalid", ",".join(errs))
        if doc is None:
            return _error(404, "overlay_not_found", "chart_overlay_events.json not found")
        val = validate_overlay_document(doc)
        if val:
            return _error(400, "overlay_validation_failed", ",".join(val))
        if str(doc.get("symbol") or "").upper() != symbol:
            return _error(400, "symbol_mismatch", "overlay symbol mismatch")
        audit_by_pid, audit_errs = load_positions_audit()
        summary = build_summary(doc)
        snap = ws.load_bt_d46_chronological_catalog(
            symbol,
            doc,
            summary,
            audit_by_pid,
            visible=True,
        )
        snap["backtester"]["strategy_id"] = BT_D46_SID
        if audit_errs:
            snap["audit_warnings"] = audit_errs
        return snap

    @router.post("/api/research/backtester/bt-d46-chronological/sync-viewport")
    async def api_research_backtester_bt_d46_chronological_sync_viewport(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        symbol = str(body.get("symbol") or "").strip().upper()
        try:
            v0 = int(body.get("view_start_unix"))
            v1 = int(body.get("view_end_unix"))
        except (TypeError, ValueError):
            return _error(400, "viewport_required", "view_start_unix and view_end_unix required")
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        if v1 <= v0:
            return _error(400, "viewport_invalid", "invalid viewport range")
        ws = get_workspace()
        as_of_raw = body.get("as_of_unix")
        as_of_unix = int(as_of_raw) if as_of_raw is not None else None
        selected_position_id = str(body.get("position_id") or "").strip() or None
        return ws.sync_bt_d46_chronological_viewport(
            symbol,
            view_start_unix=v0,
            view_end_unix=v1,
            as_of_unix=as_of_unix,
            selected_position_id=selected_position_id,
        )

    @router.get("/api/research/backtester/bt-d85-july/meta")
    async def api_research_backtester_bt_d85_july_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .bt_d85_july_research_backtester import (
            build_summary,
            load_trade_ledger,
            validate_ledger,
        )

        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger()
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(rows)
        summary = build_summary(rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": "bt_d85_july_chart_integration_v1",
        }

    @router.post("/api/research/backtester/bt-d85-july/load")
    async def api_research_backtester_bt_d85_july_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .bt_d85_july_research_backtester import (
            STRATEGY_ID as BT_D85_SID,
            build_summary,
            load_trade_ledger,
            validate_ledger,
        )

        symbol = str(body.get("symbol") or "").strip().upper()
        visible = body.get("visible")
        if visible is None:
            visible = True
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        ws = get_workspace()
        if visible is False:
            return ws.clear_bt_d85_july_backtester(symbol)
        rows, path, errs = load_trade_ledger()
        if errs:
            return _error(400, "ledger_invalid", ",".join(errs))
        val = validate_ledger(rows)
        if val:
            return _error(400, "ledger_validation_failed", ",".join(val))
        if symbol != "DOGEUSDT":
            return _error(400, "symbol_mismatch", "BT-D85 ledger is DOGEUSDT only")
        summary = build_summary(rows, ledger_path=path)
        snap = ws.load_bt_d85_july_backtester(symbol, rows, summary, visible=True)
        snap["backtester"]["strategy_id"] = BT_D85_SID
        return snap

    @router.get("/api/research/backtester/ema59-e1c-july/meta")
    async def api_research_backtester_ema59_e1c_july_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .ema59_e1c_signal_overlay_v1 import (
            EXPECTED_SIGNAL_COUNT,
            STRATEGY_ID,
            build_marker_specs,
            build_summary,
            load_long_cross_rows,
        )

        sym = str(symbol or "").strip().upper()
        rows, path, digest, errs = load_long_cross_rows()
        marker_specs = build_marker_specs(rows)
        summary = build_summary(
            rows,
            ledger_path=path,
            source_sha256=digest,
            marker_count=len(marker_specs),
        )
        val = list(errs)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "strategy_id": STRATEGY_ID,
            "validation_errors": val,
            "expected_signal_count": EXPECTED_SIGNAL_COUNT,
            "summary": summary,
            "payload_kind": summary.get("payload_kind"),
        }

    @router.post("/api/research/backtester/ema59-e1c-july/load")
    async def api_research_backtester_ema59_e1c_july_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .ema59_e1c_signal_overlay_v1 import (
            STRATEGY_ID,
            build_marker_specs,
            build_summary,
            load_long_cross_rows,
        )

        symbol = str(body.get("symbol") or "").strip().upper()
        visible = body.get("visible")
        if visible is None:
            visible = True
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        ws = get_workspace()
        if visible is False:
            return ws.clear_ema59_e1c_july_signals_backtester(symbol)
        rows, path, digest, errs = load_long_cross_rows()
        if errs:
            return _error(400, "ledger_invalid", ",".join(errs))
        if symbol != "DOGEUSDT":
            return _error(400, "symbol_mismatch", "E1C EMA59 signals are DOGEUSDT 5m only")
        marker_specs = build_marker_specs(rows)
        summary = build_summary(
            rows,
            ledger_path=path,
            source_sha256=digest,
            marker_count=len(marker_specs),
        )
        snap = ws.load_ema59_e1c_july_signals_backtester(symbol, rows, summary, visible=True)
        snap["backtester"]["strategy_id"] = STRATEGY_ID
        return snap

    def _frozen_month_api_load(month_key: str, user: dict, body: dict[str, Any]) -> dict[str, Any]:
        from .frozen_month_research_overlay_v1 import (
            build_summary,
            get_profile,
            load_trade_ledger,
            validate_ledger,
        )

        prof = get_profile(month_key)
        symbol = str(body.get("symbol") or "").strip().upper()
        visible = body.get("visible")
        if visible is None:
            visible = True
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        ws = get_workspace()
        if visible is False:
            return ws.clear_frozen_month_research_backtester(month_key, symbol)
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(400, "ledger_invalid", ",".join(errs))
        val = validate_ledger(prof, rows)
        if val:
            return _error(400, "ledger_validation_failed", ",".join(val))
        if symbol != "DOGEUSDT":
            return _error(400, "symbol_mismatch", f"{prof.display_name} ledger is DOGEUSDT only")
        summary = build_summary(prof, rows, ledger_path=path)
        snap = ws.load_frozen_month_research_backtester(month_key, symbol, rows, summary, visible=True)
        snap["backtester"]["strategy_id"] = prof.strategy_id
        return snap

    @router.get("/api/research/backtester/bt-d94-june/meta")
    async def api_research_backtester_bt_d94_june_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .frozen_month_research_overlay_v1 import build_summary, get_profile, load_trade_ledger, validate_ledger

        prof = get_profile("june")
        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(prof, rows)
        summary = build_summary(prof, rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": prof.payload_kind,
        }

    @router.post("/api/research/backtester/bt-d94-june/load")
    async def api_research_backtester_bt_d94_june_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _frozen_month_api_load("june", user, body)

    @router.get("/api/research/backtester/bt-d100a-june/meta")
    async def api_research_backtester_bt_d100a_june_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .frozen_month_research_overlay_v1 import build_summary, get_profile, load_trade_ledger, validate_ledger

        prof = get_profile("june_d100a")
        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(prof, rows)
        summary = build_summary(prof, rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": prof.payload_kind,
        }

    @router.post("/api/research/backtester/bt-d100a-june/load")
    async def api_research_backtester_bt_d100a_june_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _frozen_month_api_load("june_d100a", user, body)

    @router.get("/api/research/backtester/bt-d91-august/meta")
    async def api_research_backtester_bt_d91_august_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .frozen_month_research_overlay_v1 import build_summary, get_profile, load_trade_ledger, validate_ledger

        prof = get_profile("august")
        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(prof, rows)
        summary = build_summary(prof, rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": prof.payload_kind,
        }

    @router.post("/api/research/backtester/bt-d91-august/load")
    async def api_research_backtester_bt_d91_august_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _frozen_month_api_load("august", user, body)

    @router.get("/api/research/backtester/bt-d108-aug-structural-sl/meta")
    async def api_research_backtester_bt_d108_aug_structural_sl_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .frozen_month_research_overlay_v1 import build_summary, get_profile, load_trade_ledger, validate_ledger

        prof = get_profile("august_d108_structural")
        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(prof, rows)
        summary = build_summary(prof, rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": prof.payload_kind,
        }

    @router.post("/api/research/backtester/bt-d108-aug-structural-sl/load")
    async def api_research_backtester_bt_d108_aug_structural_sl_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _frozen_month_api_load("august_d108_structural", user, body)

    def _short_main_v2_api_load(month_key: str, user: dict, body: dict[str, Any]) -> dict[str, Any]:
        from .short_main_v2_research_overlay_v1 import (
            build_summary,
            get_profile,
            load_trade_ledger,
            validate_ledger,
        )

        prof = get_profile(month_key)
        symbol = str(body.get("symbol") or "").strip().upper()
        visible = body.get("visible")
        if visible is None:
            visible = True
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        ws = get_workspace()
        if visible is False:
            return ws.clear_short_main_v2_research_backtester(month_key, symbol)
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(400, "ledger_invalid", ",".join(errs))
        val = validate_ledger(prof, rows)
        if val:
            return _error(400, "ledger_validation_failed", ",".join(val))
        if symbol != "DOGEUSDT":
            return _error(400, "symbol_mismatch", f"{prof.display_name} ledger is DOGEUSDT only")
        summary = build_summary(prof, rows, ledger_path=path)
        snap = ws.load_short_main_v2_research_backtester(month_key, symbol, rows, summary, visible=True)
        snap["backtester"]["strategy_id"] = prof.strategy_id
        return snap

    def _short_main_v2_api_meta(month_key: str, symbol: str) -> dict[str, Any]:
        from .short_main_v2_research_overlay_v1 import build_summary, get_profile, load_trade_ledger, validate_ledger

        prof = get_profile(month_key)
        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(prof, rows)
        summary = build_summary(prof, rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": prof.payload_kind,
        }

    @router.get("/api/research/backtester/bt-short-main-v2-june/meta")
    async def api_research_backtester_bt_short_main_v2_june_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        return _short_main_v2_api_meta("june", symbol)

    @router.post("/api/research/backtester/bt-short-main-v2-june/load")
    async def api_research_backtester_bt_short_main_v2_june_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _short_main_v2_api_load("june", user, body)

    @router.get("/api/research/backtester/bt-short-main-v2-july/meta")
    async def api_research_backtester_bt_short_main_v2_july_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        return _short_main_v2_api_meta("july", symbol)

    @router.post("/api/research/backtester/bt-short-main-v2-july/load")
    async def api_research_backtester_bt_short_main_v2_july_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _short_main_v2_api_load("july", user, body)

    @router.get("/api/research/backtester/bt-short-main-v2-august/meta")
    async def api_research_backtester_bt_short_main_v2_august_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        return _short_main_v2_api_meta("august", symbol)

    @router.post("/api/research/backtester/bt-short-main-v2-august/load")
    async def api_research_backtester_bt_short_main_v2_august_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _short_main_v2_api_load("august", user, body)

    @router.get("/api/research/backtester/bt-short-main-v2-september-partial/meta")
    async def api_research_backtester_bt_short_main_v2_september_partial_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        return _short_main_v2_api_meta("september", symbol)

    @router.post("/api/research/backtester/bt-short-main-v2-september-partial/load")
    async def api_research_backtester_bt_short_main_v2_september_partial_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _short_main_v2_api_load("september", user, body)

    @router.post("/api/research/backtester/bt-long-v3-phase3a/load")
    async def api_research_backtester_bt_long_v3_phase3a_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _frozen_month_api_load("long_v3_phase3a", user, body)

    @router.get("/api/research/backtester/bt-long-v3-phase3a/meta")
    async def api_research_backtester_bt_long_v3_phase3a_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .frozen_month_research_overlay_v1 import build_summary, get_profile, load_trade_ledger, validate_ledger

        prof = get_profile("long_v3_phase3a")
        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(prof, rows)
        summary = build_summary(prof, rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": prof.payload_kind,
        }

    @router.post("/api/research/backtester/bt-long-v3-phase3g-sept-sl-cap/load")
    async def api_research_backtester_bt_long_v3_phase3g_sept_sl_cap_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return _frozen_month_api_load("long_v3_phase3g_sept_sl_cap", user, body)

    @router.get("/api/research/backtester/bt-long-v3-phase3g-sept-sl-cap/meta")
    async def api_research_backtester_bt_long_v3_phase3g_sept_sl_cap_meta(
        user: dict = Depends(require_auth),
        symbol: str = Query("DOGEUSDT"),
    ):
        from .frozen_month_research_overlay_v1 import build_summary, get_profile, load_trade_ledger, validate_ledger

        prof = get_profile("long_v3_phase3g_sept_sl_cap")
        sym = str(symbol or "").strip().upper()
        rows, path, errs = load_trade_ledger(prof)
        if errs:
            return _error(404, "ledger_missing", ",".join(errs))
        val = validate_ledger(prof, rows)
        summary = build_summary(prof, rows, ledger_path=path)
        if sym != "DOGEUSDT":
            val.append("symbol_mismatch")
        return {
            "success": not val,
            "symbol": sym,
            "validation_errors": val,
            "summary": summary,
            "payload_kind": prof.payload_kind,
        }

    @router.post("/api/research/backtester/load")
    async def api_research_backtester_load(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        strategy_id = str(body.get("strategy_id") or "").strip()
        if strategy_id in (
            "bt_d85_july_ema_v3_no_pause_research",
            "bt_d85_july",
            "bt-d85-july",
        ):
            return await api_research_backtester_bt_d85_july_load(user=user, body=body)
        if strategy_id in (
            "bt_d94_june_ema_v3_no_pause_research",
            "bt_d94_june",
            "bt-d94-june",
        ):
            return await api_research_backtester_bt_d94_june_load(user=user, body=body)
        if strategy_id in (
            "bt_d100a_june_gap_anchor_research",
            "bt_d100a_june",
            "bt-d100a-june",
        ):
            return await api_research_backtester_bt_d100a_june_load(user=user, body=body)
        if strategy_id in (
            "bt_d91_august_ema_v3_no_pause_research",
            "bt_d91_august",
            "bt-d91-august",
        ):
            return await api_research_backtester_bt_d91_august_load(user=user, body=body)
        if strategy_id in (
            "bt_d108_aug_structural_sl_research",
            "bt_d108_aug_structural",
            "bt-d108-aug-structural-sl",
        ):
            return await api_research_backtester_bt_d108_aug_structural_sl_load(user=user, body=body)
        if strategy_id in (
            "short_main_v2_june_combined_exit_research",
            "short-main-v2-june",
        ):
            return await api_research_backtester_bt_short_main_v2_june_load(user=user, body=body)
        if strategy_id in (
            "short_main_v2_july_combined_exit_research",
            "short-main-v2-july",
        ):
            return await api_research_backtester_bt_short_main_v2_july_load(user=user, body=body)
        if strategy_id in (
            "short_main_v2_august_combined_exit_research",
            "short-main-v2-august",
        ):
            return await api_research_backtester_bt_short_main_v2_august_load(user=user, body=body)
        if strategy_id in (
            "short_main_v2_september_partial_combined_exit_research",
            "short-main-v2-september-partial",
        ):
            return await api_research_backtester_bt_short_main_v2_september_partial_load(user=user, body=body)
        if strategy_id in (
            "long_v3_phase3a_jun_sep_frozen_a_research",
            "long_v3_phase3a",
            "bt-long-v3-phase3a",
        ):
            return await api_research_backtester_bt_long_v3_phase3a_load(user=user, body=body)
        if strategy_id in (
            "long_v3_phase3g_sept_2026_sl_cap_1p2_research",
            "long_v3_phase3g_sept_sl_cap",
            "bt-long-v3-phase3g-sept-sl-cap",
        ):
            return await api_research_backtester_bt_long_v3_phase3g_sept_sl_cap_load(user=user, body=body)
        if strategy_id in (POOL_LANDSCAPE_BT_D7_STRATEGY_ID,):
            symbol = str(body.get("symbol") or "").strip().upper()
            visible = body.get("visible")
            if visible is None:
                visible = True
            return _bt_d12_latest_workspace_response(symbol, visible=bool(visible))
        if strategy_id in (SETUP_SCANNER_BT_D23_STRATEGY_ID,):
            return await api_research_backtester_bt_d23_setup_scanner_load(user=user, body=body)
        if strategy_id in (DYNAMIC_SELECTOR_BT_D26_STRATEGY_ID,):
            return await api_research_backtester_bt_d26_dynamic_selector_load(user=user, body=body)
        if strategy_id in (CHRONOLOGICAL_BT_D46_STRATEGY_ID,):
            return await api_research_backtester_bt_d46_chronological_load(user=user, body=body)
        if strategy_id in (
            "ob_exit_pool_liquidity_v1",
            "ob_exit_pool_liquidity_v1_phase1h",
            "ob_exit_pool_liquidity_v1_phase1e",
            "exit_pool",
            "exit_pool_liquidity",
            "exit_pool_phase1e",
        ):
            from .exit_pool_backtester import build_position_specs, resolve_baseline

            symbol = str(body.get("symbol") or "").strip().upper()
            if not symbol:
                return _error(400, "symbol_required", "symbol required")
            ws = get_workspace()
            # Hard-clear every leftover long/short position before loading ours.
            # The screenshot issue was old Stoch/NAP shorts still painted on chart.
            for other in (
                "stoch_fade",
                "cluster_sweep_ema_9_20_59",
                "ema_dual_cross_multisource_v1",
                "ema_zone_microstructure_confirmation_v1",
                "a_plus_liquidity_pool_signal_scanner_v1",
                "a_plus_nested_ask_pool_edge_short_v1",
            ):
                ws.clear_backtester_strategy(symbol, strategy_id=other)

            existing_ours = [
                d
                for d in ws.drawings.get_drawings(symbol, include_hidden=True)
                if (d.metadata or {}).get("strategy_id") == "ob_exit_pool_liquidity_v1"
                or str(d.drawing_id).startswith("exit-pool-")
            ]
            # Toggle off when already showing our longs (unless forced visible).
            if existing_ours and body.get("visible") is not True:
                ws._clear_all_position_drawings(symbol)
                return ws.clear_exit_pool_backtester(symbol)
            if body.get("visible") is False:
                ws._clear_all_position_drawings(symbol)
                return ws.clear_exit_pool_backtester(symbol)

            ws._clear_all_position_drawings(symbol)
            # Also force-off A+/EZM/NAP marker layers (source of 21/09 false signals).
            ws.set_pool_signals_display_mode("off", symbol)
            ws.set_ezm_visible(False, symbol)
            try:
                ws.set_nested_ask_pool_visible(False, symbol)
            except Exception:
                pass

            try:
                specs, meta = build_position_specs(
                    symbol=symbol,
                    strategy_id=strategy_id,
                    baseline=str(body.get("baseline") or "") or None,
                )
            except FileNotFoundError as exc:
                return _error(404, "report_missing", str(exc))
            snap = ws.import_exit_pool_backtester(symbol, specs, meta=meta)
            bt = dict(snap.get("backtester") or {})
            if meta.get("time_span"):
                # Prefer Z suffix for reliable JS Date.parse / zoom.
                span = dict(meta["time_span"])
                for key in ("start", "end", "focus"):
                    if key in span and isinstance(span[key], str):
                        span[key] = span[key].replace("+00:00", "Z")
                bt["time_span"] = span
            bt["side_filter"] = "long_only"
            summary = meta.get("summary") or {}
            bt["n_expected_longs"] = int(
                summary.get("n_traded")
                or summary.get("n_signals")
                or len(specs)
                or 0
            )
            bt["n_signals"] = int(summary.get("n_signals") or 0)
            bt["n_ignored"] = int(summary.get("n_ignored") or 0)
            report_path = str(meta.get("report_path") or "")
            bt["report_name"] = Path(report_path).name if report_path else ""
            bt["baseline"] = meta.get("baseline") or resolve_baseline(strategy_id)
            bt["baseline_label"] = meta.get("baseline_label") or bt["baseline"]
            snap["backtester"] = bt
            return snap
        if strategy_id in ("cluster_sweep_ema_9_20_59", "cluster_sweep"):
            # Toggle / show last cluster-sweep run markers
            symbol = str(body.get("symbol") or "").strip().upper()
            visible = body.get("visible")
            ws = get_workspace()
            if visible is None:
                cur = bool((ws.snapshot().get("cluster_sweep") or {}).get("visible"))
                visible = not cur
            snap = ws.set_cluster_sweep_visible(bool(visible), symbol or None)
            return snap
        if strategy_id in ("ema_dual_cross_multisource_v1", "ema_dual_cross"):
            symbol = str(body.get("symbol") or "").strip().upper()
            visible = body.get("visible")
            ws = get_workspace()
            if visible is None:
                cur = bool((ws.snapshot().get("ema_dual_cross") or {}).get("visible"))
                visible = not cur
            snap = ws.set_ema_dual_cross_visible(bool(visible), symbol or None)
            return snap
        if strategy_id in ("ema_zone_microstructure_confirmation_v1", "ezm"):
            symbol = str(body.get("symbol") or "").strip().upper()
            visible = body.get("visible")
            layer_mode = body.get("ezm_layer_mode") or body.get("layer_mode")
            layer_only = bool(body.get("layer_only"))
            ws = get_workspace()
            if layer_mode is not None and layer_only:
                snap = ws.set_ezm_layer_mode(str(layer_mode), symbol or None)
                return snap
            if visible is None:
                cur = bool((ws.snapshot().get("ezm") or {}).get("visible"))
                visible = not cur
            snap = ws.set_ezm_visible(
                bool(visible),
                symbol or None,
                layer_mode=str(layer_mode) if layer_mode is not None else None,
            )
            return snap
        if strategy_id in (
            "a_plus_nested_ask_pool_edge_short_v1",
            "nested_ask_pool_edge_short_v1",
            "nested_ask_pool",
        ):
            symbol = str(body.get("symbol") or "").strip().upper()
            visible = body.get("visible")
            ws = get_workspace()
            if visible is None:
                cur = bool((ws.snapshot().get("nested_ask_pool") or {}).get("visible"))
                visible = not cur
            if symbol and body.get("clear_other_strategies"):
                for other in (
                    "stoch_fade",
                    "cluster_sweep_ema_9_20_59",
                    "ema_dual_cross_multisource_v1",
                    "ema_zone_microstructure_confirmation_v1",
                    "a_plus_liquidity_pool_signal_scanner_v1",
                ):
                    ws.clear_backtester_strategy(symbol, strategy_id=other)
            return ws.set_nested_ask_pool_visible(bool(visible), symbol or None)
        if strategy_id in (
            "a_plus_liquidity_pool_signal_scanner_v1",
            "a_plus_pool_signal_scanner_v1",
            "pool_signals",
            "a_plus",
        ):
            from pathlib import Path

            from .pool_signals_backtester import (
                auto_import_latest_for_symbol,
                load_run_dir_payload,
                load_scanner_payload_from_results,
            )

            symbol = str(body.get("symbol") or "").strip().upper()
            display_mode = body.get("display_mode") or body.get("pool_signals_mode")
            layer_only = bool(body.get("layer_only"))
            ws = get_workspace()
            # Never mix A+ pool markers with leftover stoch/wave_fade overlays
            if symbol and (
                body.get("clear_other_strategies")
                or layer_only
                or display_mode is not None
            ):
                ws.clear_backtester_strategy(symbol, strategy_id="stoch_fade")
                ws.clear_backtester_strategy(symbol, strategy_id="cluster_sweep_ema_9_20_59")
                ws.clear_backtester_strategy(symbol, strategy_id="ema_dual_cross_multisource_v1")
                ws.clear_backtester_strategy(symbol, strategy_id="ema_zone_microstructure_confirmation_v1")
                ws.clear_backtester_strategy(symbol, strategy_id="a_plus_nested_ask_pool_edge_short_v1")

            def _ensure_run_for_symbol(sym: str) -> str | None:
                """Import latest results when workspace has no confirmed rows for sym."""
                run = ws._pool_signals_run or {}
                run_sym = str((run.get("meta") or {}).get("symbol") or "").upper()
                has = bool(run.get("confirmed")) and (not sym or not run_sym or run_sym == sym)
                if has and not body.get("force_reimport"):
                    return None
                if body.get("auto_import") is False:
                    return "auto_import_disabled"
                payload = auto_import_latest_for_symbol(sym)
                if payload is None:
                    return f"Keine APS-Results mit confirmed_signals für {sym}"
                ws.store_pool_signals_run(payload)
                return None

            if layer_only and display_mode is not None:
                msg = None
                if symbol and str(display_mode).lower() not in {"off", "aus", "none", "0"}:
                    msg = _ensure_run_for_symbol(symbol)
                snap = ws.set_pool_signals_display_mode(str(display_mode), symbol or None)
                if msg:
                    snap.setdefault("pool_signals", {})["message"] = msg
                    snap.setdefault("backtester", {})["message"] = msg
                elif symbol and (ws._pool_signals_run or {}).get("meta", {}).get("import_path"):
                    ip = (ws._pool_signals_run or {}).get("meta", {}).get("import_path")
                    note = f"import {Path(str(ip)).name}"
                    snap.setdefault("pool_signals", {})["message"] = note
                return snap
            import_path = str(body.get("import_path") or "").strip()
            if import_path:
                p = Path(import_path)
                payload = load_run_dir_payload(p, symbol=symbol or None)
                sym = symbol or str((payload.get("meta") or {}).get("symbol") or "").upper()
                snap = ws.store_pool_signals_run(payload)
                if display_mode is not None:
                    snap = ws.set_pool_signals_display_mode(str(display_mode), sym or None)
                return snap
            if body.get("confirmed") is not None or body.get("result") is not None:
                raw = body.get("result") if body.get("result") is not None else body
                payload = load_scanner_payload_from_results(raw) if "confirmed" in raw else raw
                snap = ws.store_pool_signals_run(payload)
                if display_mode is not None:
                    sym = str((payload.get("meta") or {}).get("symbol") or symbol).upper()
                    snap = ws.set_pool_signals_display_mode(str(display_mode), sym or None)
                elif ws._pool_signals_display_mode != "off":
                    sym = str((payload.get("meta") or {}).get("symbol") or symbol).upper()
                    snap = ws.set_pool_signals_display_mode(ws._pool_signals_display_mode, sym or None)
                return snap
            if display_mode is not None:
                if symbol and str(display_mode).lower() not in {"off", "aus", "none", "0"}:
                    _ensure_run_for_symbol(symbol)
                return ws.set_pool_signals_display_mode(str(display_mode), symbol or None)
            return ws.snapshot()

        from .stoch_backtester import fetch_stoch_signal_rows

        symbol = str(body.get("symbol") or "").strip().upper()
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        # Clear cluster-sweep markers when loading stoch so strategies don't mix
        get_workspace().clear_backtester_strategy(symbol, strategy_id="cluster_sweep_ema_9_20_59")
        hours = int(body.get("hours") or 48)
        strategy_version = str(body.get("strategy_version") or "").strip() or None
        source = str(body.get("source") or "").strip() or None
        job_id = str(body.get("job_id") or "").strip() or None
        evaluation_id = str(body.get("evaluation_id") or "").strip() or None
        if evaluation_id:
            source = "FROZEN_RESEARCH_EVALUATION"
        out = await asyncio.to_thread(
            fetch_stoch_signal_rows,
            symbol=symbol,
            hours=hours,
            strategy_version=strategy_version,
            source=source,
            job_id=job_id,
            evaluation_id=evaluation_id,
        )
        rows, err = out[0], out[1]
        job_meta = out[2] if len(out) > 2 else {}
        if err:
            code = 400 if err in (
                "FROZEN_STRATEGY_REQUIRES_RESEARCH_JOB",
                "JOB_NOT_SELECTABLE",
                "JOB_ID_INVALID",
                "JOB_NOT_FOUND",
                "JOB_ARTIFACT_INVALID",
                "FROZEN_IDENTITY_MISMATCH",
            ) else 503
            return _error(code, "signal_feed_unavailable", err)
        snap = get_workspace().import_stoch_backtester(symbol, rows)
        bt = dict(snap.get("backtester") or {})
        if source == "FROZEN_RESEARCH_EVALUATION" or evaluation_id:
            first = rows[0] if rows else {}
            job = job_meta if isinstance(job_meta, dict) else {}
            bt["source"] = "FROZEN_RESEARCH_EVALUATION"
            bt["job_id"] = job_id or job.get("job_id")
            bt["evaluation_id"] = evaluation_id
            bt["strategy_version"] = "wave_fade_frozen_f16ae32"
            bt["exit_policy"] = "NO_BE50"
            bt["outcomes_computed"] = True
            bt["display_mode"] = "FROZEN_NO_BE50_EVALUATED"
            bt["signal_strategy_version"] = "wave_fade_frozen_f16ae32"
            bt["signal_start"] = job.get("signal_start") or first.get("job_signal_start")
            bt["signal_end_exclusive"] = job.get("signal_end_exclusive") or first.get(
                "job_signal_end_exclusive"
            )
            bt["message"] = "NO_BE50 · SL_FIRST · Entry/TP/SL/Exit · WIN/LOSS/OPEN · PnL basis gross"
        elif source == "FROZEN_RESEARCH_JOB" or job_id:
            first = rows[0] if rows else {}
            job = job_meta if isinstance(job_meta, dict) else {}
            bt["source"] = "FROZEN_RESEARCH_JOB"
            bt["job_id"] = job_id or job.get("job_id")
            bt["strategy_version"] = str(
                job.get("strategy_version")
                or first.get("strategy_version")
                or "wave_fade_frozen_f16ae32"
            )
            bt["outcomes_computed"] = False
            bt["display_mode"] = "PLANNED_NO_OUTCOME"
            bt["signal_start"] = job.get("signal_start") or first.get("job_signal_start")
            bt["signal_end_exclusive"] = job.get("signal_end_exclusive") or first.get(
                "job_signal_end_exclusive"
            )
            bt["plan_horizon"] = "4h visual projection only"
            bt["message"] = (
                "PLANNED_NO_OUTCOME · Entry/TP/SL · Outcomes nicht berechnet · "
                "4h-Planhorizont nur visuelle Projektion"
            )
        else:
            bt["strategy_version"] = strategy_version or "wave_fade_no_be50_v1"
        if strategy_version == "POOL_ORDER_PLAN_V1" and not rows:
            bt["message"] = f"Pool-V1 hat keine Signale für {symbol}"
        if strategy_version == "EMA_POOL_TREND_FLIP_V1" and not rows:
            bt["message"] = f"EMA Pool Trend Flip V1 hat keine Signale für {symbol}"
        bt["strategy_id"] = "stoch_fade"
        snap["backtester"] = bt
        return snap

    @router.post("/api/research/backtester/run")
    async def api_research_backtester_run(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        """Run a research strategy backtest. Stoch Fade remains job-based."""
        strategy_id = str(body.get("strategy_id") or "").strip()
        symbol = str(body.get("symbol") or "").strip().upper()
        if not symbol:
            return _error(400, "symbol_required", "symbol required")
        if "," in symbol or " " in symbol:
            return _error(400, "single_symbol_required", "exactly one symbol per run")
        start_raw = body.get("start")
        end_raw = body.get("end")
        if not start_raw or not end_raw:
            return _error(400, "range_required", "start and end required (ISO UTC)")
        try:
            start = datetime.fromisoformat(str(start_raw).replace("Z", "+00:00"))
            end = datetime.fromisoformat(str(end_raw).replace("Z", "+00:00"))
        except ValueError:
            return _error(400, "invalid_time", "start/end must be ISO UTC")

        if strategy_id in ("ema_dual_cross_multisource_v1", "ema_dual_cross"):
            from .ema_dual_cross_backtester import run_ema_dual_cross_backtest

            timeframe = str(body.get("timeframe") or "15m").strip() or "15m"
            try:
                edc_kw: dict[str, Any] = {}
                if "enable_sync_cross" in body:
                    edc_kw["enable_sync_cross"] = bool(body.get("enable_sync_cross"))
                if "enable_compressed_rebound" in body:
                    edc_kw["enable_compressed_rebound"] = bool(body.get("enable_compressed_rebound"))
                result = await asyncio.to_thread(
                    run_ema_dual_cross_backtest,
                    symbol=symbol,
                    timeframe=timeframe,
                    start=start,
                    end=end,
                    show_candidates=bool(body.get("show_candidates", True)),
                    show_allow=bool(body.get("show_allow", True)),
                    show_block=bool(body.get("show_block", False)),
                    show_inconclusive=bool(body.get("show_inconclusive", False)),
                    show_rejected=bool(body.get("show_rejected", False)),
                    **edc_kw,
                )
            except KeyError:
                return _error(404, "unknown_symbol", f"unknown symbol {symbol}")
            except ValueError as exc:
                return _error(400, "invalid_params", str(exc))
            except Exception as exc:  # noqa: BLE001
                return _error(503, "ema_dual_cross_failed", str(exc))
            ws = get_workspace()
            ws.clear_backtester_strategy(symbol, strategy_id="cluster_sweep_ema_9_20_59")
            ws.clear_backtester_strategy(symbol, strategy_id="stoch_fade")
            ws.clear_backtester_strategy(symbol, strategy_id="ema_zone_microstructure_confirmation_v1")
            snap = ws.store_ema_dual_cross_run(result)
            snap["ema_dual_cross_result"] = {
                "meta": result.get("meta"),
                "coverage": result.get("coverage"),
                "summary": result.get("summary"),
                "n_candidates": len(result.get("candidates") or []),
                "candidates": result.get("candidates"),
            }
            return snap

        if strategy_id in (
            "a_plus_liquidity_pool_signal_scanner_v1",
            "a_plus_pool_signal_scanner_v1",
            "pool_signals",
            "a_plus",
        ):
            from .pool_signals_backtester import run_pool_signals_backtest

            try:
                payload = await asyncio.to_thread(
                    run_pool_signals_backtest,
                    symbol=symbol,
                    start=start,
                    end=end,
                )
            except ValueError as exc:
                return _error(400, "invalid_params", str(exc))
            except Exception as exc:  # noqa: BLE001
                return _error(503, "pool_signals_failed", str(exc))
            ws = get_workspace()
            ws.clear_backtester_strategy(symbol, strategy_id="stoch_fade")
            ws.clear_backtester_strategy(symbol, strategy_id="cluster_sweep_ema_9_20_59")
            ws.clear_backtester_strategy(symbol, strategy_id="ema_dual_cross_multisource_v1")
            ws.clear_backtester_strategy(symbol, strategy_id="ema_zone_microstructure_confirmation_v1")
            ws.clear_backtester_strategy(symbol, strategy_id="a_plus_nested_ask_pool_edge_short_v1")
            snap = ws.store_pool_signals_run(payload)
            mode = str(body.get("display_mode") or "confirmed")
            snap = ws.set_pool_signals_display_mode(mode, symbol)
            snap["pool_signals_result"] = {
                "meta": payload.get("meta"),
                "n_confirmed": len(payload.get("confirmed") or []),
                "n_debug_rows": len(payload.get("debug_rows") or []),
            }
            return snap

        if strategy_id in (
            "a_plus_nested_ask_pool_edge_short_v1",
            "nested_ask_pool_edge_short_v1",
            "nested_ask_pool",
        ):
            from .nested_ask_pool_jobs import start_nested_ask_pool_job

            start = body.get("start") or body.get("signal_start")
            end = body.get("end") or body.get("signal_end_exclusive") or body.get("end_exclusive")
            payload, code = await asyncio.to_thread(
                start_nested_ask_pool_job,
                symbol=symbol,
                start=str(start or ""),
                end=str(end or ""),
                show_rejected=bool(body.get("show_rejected")),
            )
            if code != 200:
                return JSONResponse(payload, status_code=code)
            return payload

        if strategy_id not in ("cluster_sweep_ema_9_20_59", "cluster_sweep"):
            return _error(
                400,
                "unsupported_strategy",
                "Unterstützt: cluster_sweep_ema_9_20_59, ema_dual_cross_multisource_v1, "
                "a_plus_liquidity_pool_signal_scanner_v1, a_plus_nested_ask_pool_edge_short_v1",
            )
        from .cluster_sweep_backtester import run_cluster_sweep_backtest

        timeframe = str(body.get("timeframe") or "5m").strip() or "5m"
        debug_low = bool(body.get("debug_low_pool") or body.get("debug_low_pool_zones"))
        min_pools = int(body.get("minimum_cluster_pools") or (1 if debug_low else 3))
        try:
            result = await asyncio.to_thread(
                run_cluster_sweep_backtest,
                symbol=symbol,
                timeframe=timeframe,
                start=start,
                end=end,
                minimum_cluster_pools=min_pools,
                ema_fast=int(body.get("ema_fast") or 9),
                ema_medium=int(body.get("ema_medium") or 20),
                ema_slow=int(body.get("ema_slow") or 59),
                show_detail_markers=bool(body.get("show_detail_markers")),
                debug_low_pool=debug_low,
                expire_bars=int(body.get("expire_bars") or 24),
            )
        except KeyError:
            return _error(404, "unknown_symbol", f"unknown symbol {symbol}")
        except ValueError as exc:
            return _error(400, "invalid_params", str(exc))
        except Exception as exc:  # noqa: BLE001
            return _error(503, "cluster_sweep_failed", str(exc))

        # Clear other strategy markers for this symbol
        get_workspace().clear_backtester_strategy(symbol, strategy_id="stoch_fade")
        get_workspace().clear_backtester_strategy(symbol, strategy_id="ema_dual_cross_multisource_v1")
        get_workspace().clear_backtester_strategy(symbol, strategy_id="ema_zone_microstructure_confirmation_v1")
        snap = get_workspace().store_cluster_sweep_run(result)
        snap["cluster_sweep_result"] = {
            "meta": result.get("meta"),
            "coverage": result.get("coverage"),
            "n_events": len(result.get("events") or []),
            "events": result.get("events"),
        }
        return snap

    @router.post("/api/research/backtester/cluster-sweep/nav")
    async def api_research_cluster_sweep_nav(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        delta = body.get("delta")
        index = body.get("index")
        return get_workspace().navigate_cluster_sweep_event(
            delta=int(delta or 0),
            index=None if index is None else int(index),
        )

    @router.post("/api/research/backtester/ema-dual-cross/nav")
    async def api_research_ema_dual_cross_nav(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        delta = body.get("delta")
        index = body.get("index")
        return get_workspace().navigate_ema_dual_cross_candidate(
            delta=int(delta or 0),
            index=None if index is None else int(index),
        )

    @router.get("/api/research/nested-ask-pool/status")
    async def api_research_nested_ask_pool_status(
        user: dict = Depends(require_auth),
        job_id: str = Query(...),
    ):
        from .nested_ask_pool_jobs import nested_ask_pool_job_status

        payload, code = await asyncio.to_thread(nested_ask_pool_job_status, job_id)
        if code != 200:
            return JSONResponse(payload, status_code=code)
        return payload

    @router.post("/api/research/nested-ask-pool/import")
    async def api_research_nested_ask_pool_import(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .nested_ask_pool_jobs import import_nested_ask_pool_job_to_workspace

        payload, code = await asyncio.to_thread(
            import_nested_ask_pool_job_to_workspace,
            job_id=str(body.get("job_id") or ""),
        )
        if code != 200:
            return JSONResponse(payload, status_code=code)
        return payload

    @router.post("/api/research/ezm/run")
    async def api_research_ezm_run(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .ezm_jobs import start_ezm_research_job

        payload, code = await asyncio.to_thread(
            start_ezm_research_job,
            symbol=str(body.get("symbol") or ""),
            start=str(body.get("start") or body.get("signal_start") or ""),
            end=str(body.get("end") or body.get("signal_end_exclusive") or ""),
            computation_mode=str(body.get("computation_mode") or "") or None,
        )
        if code != 200:
            return JSONResponse(payload, status_code=code)
        return payload

    @router.get("/api/research/ezm/status")
    async def api_research_ezm_status(
        user: dict = Depends(require_auth),
        job_id: str = Query(...),
    ):
        from .ezm_jobs import ezm_job_status

        payload, code = await asyncio.to_thread(ezm_job_status, job_id)
        if code != 200:
            return JSONResponse(payload, status_code=code)
        return payload

    @router.post("/api/research/ezm/import")
    async def api_research_ezm_import(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .ezm_jobs import import_ezm_job_to_workspace

        payload, code = await asyncio.to_thread(
            import_ezm_job_to_workspace,
            job_id=str(body.get("job_id") or ""),
            symbol=str(body.get("symbol") or ""),
        )
        if code != 200:
            return JSONResponse(payload, status_code=code)
        return payload

    @router.post("/api/research/drawings/tool")
    async def api_research_drawings_tool(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().set_drawing_tool(str(body.get("tool") or "select"))

    @router.post("/api/research/drawings/event")
    async def api_research_drawings_event(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_http_request_timing_v1 import http_request_timing_scope

        corr = str(body.get("correlation_id") or body.get("drag_id") or body.get("overlay_id") or "") or None
        with http_request_timing_scope(endpoint="POST /api/research/drawings/event", correlation_id=corr) as http_t:
            http_t.mark("endpoint_entry")
            snap = get_workspace().handle_event(body)
            http_t.mark("handle_event_return")
            if body.get("type") == "drag":
                from . import hlm_dev_runtime_v1 as hlm_dev
                from .manual_long_box_orders_v1 import (
                    drawing_drag_triggers_entry_sync,
                    sync_pass,
                )

                from .hlm_drawing_ownership_v1 import drawing_blocks_mlb_exchange_sync

                if (
                    not hlm_dev.dev_mode_enabled()
                    and body.get("entry_price") is not None
                    and drawing_drag_triggers_entry_sync(body)
                    and not drawing_blocks_mlb_exchange_sync(body)
                ):
                    try:
                        sync_pass(
                            drag_mode=str(body.get("mode") or ""),
                            overlay_id=str(body.get("overlay_id") or "") or None,
                        )
                    except Exception:
                        pass
            if isinstance(snap, dict):
                snap = dict(snap)
                snap["http_request_timing"] = http_t.to_dict()
            http_t.mark("response_serialization")
        return snap

    def _hlm_dev_order_block() -> JSONResponse | None:
        from . import hlm_dev_runtime_v1 as hlm_dev

        if not hlm_dev.dev_mode_enabled():
            return None
        return JSONResponse(
            {
                "ok": False,
                "error": "hlm_dev_orders_disabled",
                "message": "HLM dev sandbox: live manual-long-box routes are disabled",
                "runtime": hlm_dev.dev_runtime_banner(),
            },
            status_code=403,
        )

    @router.post("/api/research/manual-long-box/prepare")
    async def api_mlb_prepare(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        blocked = _hlm_dev_order_block()
        if blocked is not None:
            return blocked
        from . import manual_long_box_orders_v1 as mlb

        return await asyncio.to_thread(mlb.prepare_place, body)

    @router.post("/api/research/manual-long-box/confirm")
    async def api_mlb_confirm(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        blocked = _hlm_dev_order_block()
        if blocked is not None:
            return blocked
        from . import manual_long_box_orders_v1 as mlb

        return await asyncio.to_thread(mlb.confirm_place, body)

    @router.post("/api/research/manual-long-box/cancel/prepare")
    async def api_mlb_cancel_prepare(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        blocked = _hlm_dev_order_block()
        if blocked is not None:
            return blocked
        from . import manual_long_box_orders_v1 as mlb

        return await asyncio.to_thread(mlb.prepare_cancel, body)

    @router.post("/api/research/manual-long-box/cancel/confirm")
    async def api_mlb_cancel_confirm(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        blocked = _hlm_dev_order_block()
        if blocked is not None:
            return blocked
        from . import manual_long_box_orders_v1 as mlb

        return await asyncio.to_thread(mlb.confirm_cancel, body)

    @router.post("/api/research/manual-long-box/status")
    async def api_mlb_status(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from . import manual_long_box_orders_v1 as mlb

        return await asyncio.to_thread(mlb.status_bulk, body)

    @router.get("/api/research/manual-long-box/sizing-config")
    async def api_mlb_sizing_config(user: dict = Depends(require_auth)):
        from . import manual_long_box_orders_v1 as mlb

        return await asyncio.to_thread(mlb.sizing_config)

    @router.get("/api/research/drawings/health")
    async def api_research_drawings_health(user: dict = Depends(require_auth)):
        from .drawing_health import compute_drawing_health
        from .workspace_session import DRAWINGS_PATH

        return {
            "success": True,
            **compute_drawing_health(get_workspace().drawings, DRAWINGS_PATH),
        }

    @router.post("/api/research/drawings/delete")
    async def api_research_drawings_delete(user: dict = Depends(require_auth)):
        snap = get_workspace().delete_selected()
        dd = snap.get("drawing_delete") or {}
        if dd.get("success") is False and dd.get("error") == "persist_failed":
            return JSONResponse(status_code=503, content=snap)
        return snap

    @router.post("/api/research/drawings/clear")
    async def api_research_drawings_clear(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().clear_drawings(str(body.get("symbol") or "").upper())

    @router.post("/api/research/drawings/cancel")
    async def api_research_drawings_cancel(user: dict = Depends(require_auth)):
        return get_workspace().cancel_drawing()

    @router.post("/api/research/drawings/style")
    async def api_research_drawings_style(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        return get_workspace().apply_style(
            color=body.get("color"),
            width=body.get("width"),
        )

    @router.post("/api/research/drawings/extend-right")
    async def api_research_drawings_extend_right(user: dict = Depends(require_auth)):
        return get_workspace().toggle_selected_extend_right()

    @router.get("/api/research/overlays")
    async def api_research_overlays(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        timeframe: str = Query("5m"),
        limit: Optional[int] = Query(None, ge=1, le=3000),
    ):
        ws = get_workspace()
        try:
            candles = await asyncio.to_thread(
                candle_objects, symbol, timeframe, limit=limit
            )
        except KeyError:
            return _error(404, "unknown_symbol", f"no 1m candles for {symbol}")
        except ValueError as exc:
            return _error(400, str(exc), str(exc))
        lld_objs, lld_ema, clusters = ws.lld_objects(candles)
        overlays = ws.composed_overlays(str(symbol).upper(), str(timeframe), lld_objs)
        return {
            "success": True,
            "symbol": str(symbol).upper(),
            "timeframe": timeframe,
            "overlays": overlays,
            "lld_ema": lld_ema,
            "clusters": clusters,
        }

    @router.get("/api/research/position")
    async def api_research_position_get(user: dict = Depends(require_auth)):
        pos = get_workspace().selected_position()
        if pos is None:
            return _error(404, "no_position", "no selected position")
        return {"success": True, "position": pos, **get_workspace().snapshot()}

    @router.post("/api/research/position")
    async def api_research_position_post(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        try:
            return get_workspace().update_position(body)
        except KeyError:
            return _error(404, "unknown_drawing", "unknown drawing")
        except ValueError as exc:
            return _error(400, "invalid_position", str(exc))

    @router.get("/api/research/hlm/status")
    async def api_hlm_status(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
    ):
        from .hlm_hedge_service_v1 import hlm_status
        from .hlm_panel_state_v1 import load_panel_state
        from .hlm_sim_gate_v1 import require_sim_mode

        try:
            require_sim_mode()
        except Exception as exc:
            return _error(403, "hlm_sim_disabled", str(exc))

        sym = str(symbol or "").strip().upper()
        return {
            "success": True,
            **hlm_status(get_workspace(), symbol=sym),
            "panel": load_panel_state(),
        }

    @router.get("/api/research/hlm/instrument")
    async def api_hlm_instrument(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
    ):
        from .hlm_instrument_precision_v1 import instrument_for_status

        sym = str(symbol or "").strip().upper()
        return {"success": True, **instrument_for_status(sym)}

    @router.get("/api/research/hlm/worker/status")
    def api_hlm_worker_status(user: dict = Depends(require_auth)):
        from .hlm_worker_status_v1 import load_worker_status

        out = load_worker_status()
        try:
            from .hlm_autonomous_worker_v1 import autonomous_worker_status_snapshot

            out["autonomous_worker_live"] = autonomous_worker_status_snapshot()
        except Exception:
            pass
        return out

    @router.post("/api/research/hlm/private-ws/ensure")
    async def api_hlm_private_ws_ensure(
        user: dict = Depends(require_auth),
        body: dict[str, Any] | None = None,
    ):
        from .hlm_private_ws_service_v1 import ensure_private_ws

        payload = body or {}
        sym = str(payload.get("symbol") or "").strip().upper() or None
        reason = str(payload.get("reason") or "panel_open")[:120]
        return {"success": True, **ensure_private_ws(symbol=sym, reason=reason)}

    @router.get("/api/research/hlm/exchange/readiness")
    async def api_hlm_exchange_readiness(user: dict = Depends(require_auth)):
        from .hlm_bybit_readonly_v1 import private_read_status

        return {"success": True, **private_read_status()}

    @router.get("/api/research/hlm/exchange/positions")
    async def api_hlm_exchange_positions(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
    ):
        from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_positions

        try:
            return {"success": True, **fetch_positions(symbol)}
        except HlmPrivateReadBlocked as exc:
            return _error(403, "hlm_private_read_blocked", str(exc))

    @router.get("/api/research/hlm/exchange/orders")
    async def api_hlm_exchange_orders(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        setup_id: str = Query(""),
    ):
        from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_open_orders
        from .hlm_order_ownership_v1 import filter_setup_orders

        try:
            payload = fetch_open_orders(symbol)
            if setup_id.strip():
                payload["setup_orders"] = filter_setup_orders(payload.get("orders") or [], setup_id.strip())
            return {"success": True, **payload}
        except HlmPrivateReadBlocked as exc:
            return _error(403, "hlm_private_read_blocked", str(exc))

    @router.get("/api/research/hlm/exchange/account")
    async def api_hlm_exchange_account(
        user: dict = Depends(require_auth),
        symbol: str = Query(""),
    ):
        from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_account_info, fetch_fee_rate, fetch_wallet_balance

        try:
            out: dict[str, Any] = {
                "account": fetch_account_info(),
                "wallet": fetch_wallet_balance(),
                "order_writes_disabled": True,
            }
            sym = str(symbol or "").strip().upper()
            if sym:
                out["fee_rate"] = fetch_fee_rate(sym)
            return {"success": True, **out}
        except HlmPrivateReadBlocked as exc:
            return _error(403, "hlm_private_read_blocked", str(exc))

    @router.post("/api/research/hlm/hedge/assign")
    async def api_hlm_hedge_assign(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_hedge_service_v1 import assign_hedge_action

        try:
            from .hlm_hedge_assign_resolve_v1 import resolve_assign_drawing_id

            ws = get_workspace()
            did = resolve_assign_drawing_id(
                ws,
                drawing_id=str(body.get("drawing_id") or "") or None,
                overlay_id=str(body.get("overlay_id") or "") or None,
            )
            return assign_hedge_action(
                ws,
                drawing_id=did,
                hedge_action=str(body.get("hedge_action") or ""),
                trigger_direction=body.get("trigger_direction"),
                drawing_lane=body.get("drawing_lane"),
            )
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_validation", str(exc))

    @router.post("/api/research/hlm/hedge/clear")
    async def api_hlm_hedge_clear(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_hedge_service_v1 import clear_hedge_action

        try:
            return clear_hedge_action(
                get_workspace(),
                drawing_id=str(body.get("drawing_id") or ""),
            )
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_validation", str(exc))

    @router.get("/api/research/hlm/panel-state")
    async def api_hlm_panel_state_get(user: dict = Depends(require_auth)):
        from .hlm_panel_state_v1 import load_panel_state

        return {"success": True, "panel": load_panel_state()}

    @router.post("/api/research/hlm/panel-state")
    async def api_hlm_panel_state_post(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_panel_state_v1 import save_panel_state

        return {"success": True, "panel": save_panel_state(body)}

    @router.get("/api/research/hlm/sim/status")
    async def api_hlm_sim_status(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
    ):
        from .hlm_manual_sim_service_v1 import sim_status_payload

        try:
            return sim_status_payload(symbol)
        except Exception as exc:
            return _error(400, "hlm_sim", str(exc))

    @router.post("/api/research/hlm/sim/reset")
    async def api_hlm_sim_reset(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_manual_sim_service_v1 import sim_reset

        try:
            return sim_reset(
                get_workspace(),
                str(body.get("symbol") or ""),
                confirmed=bool(body.get("confirm")),
            )
        except Exception as exc:
            return _error(400, "hlm_sim", str(exc))

    @router.get("/api/research/hlm/sim/entry/estimate")
    async def api_hlm_sim_entry_estimate(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        qty: str = Query(...),
        price: str = Query(...),
    ):
        from .hlm_manual_sim_service_v1 import sim_entry_estimate

        try:
            return sim_entry_estimate({"symbol": symbol, "qty": qty, "price": price})
        except Exception as exc:
            return _error(400, "hlm_sim", str(exc))

    @router.post("/api/research/hlm/sim/entry/prepare")
    async def api_hlm_sim_entry_prepare(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_manual_sim_service_v1 import sim_prepare_entry

        try:
            ws = get_workspace()
            return sim_prepare_entry(ws, body)
        except Exception as exc:
            return _error(400, "hlm_sim", str(exc))

    @router.post("/api/research/hlm/sim/entry/fill")
    async def api_hlm_sim_entry_fill(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_manual_sim_service_v1 import sim_entry_fill

        try:
            ws = get_workspace()
            return sim_entry_fill(ws, body)
        except Exception as exc:
            return _error(400, "hlm_sim", str(exc))

    @router.post("/api/research/hlm/sim/entry/cancel")
    async def api_hlm_sim_entry_cancel(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_manual_sim_service_v1 import sim_entry_cancel

        try:
            ws = get_workspace()
            return sim_entry_cancel(ws, body)
        except Exception as exc:
            return _error(400, "hlm_sim", str(exc))

    @router.post("/api/research/hlm/sim/line/fill")
    async def api_hlm_sim_line_fill(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_manual_sim_service_v1 import sim_line_fill

        try:
            ws = get_workspace()
            return sim_line_fill(ws, body)
        except Exception as exc:
            return _error(400, "hlm_sim", str(exc))


    @router.get("/api/research/hlm/live/status")
    async def api_hlm_live_status(user: dict = Depends(require_auth)):
        from .hlm_live_service_v1 import live_status_payload

        return live_status_payload()

    @router.post("/api/research/hlm/live/preview/prepare")
    async def api_hlm_live_preview_prepare(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_prepare

        try:
            return live_prepare(get_workspace(), body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.get("/api/research/hlm/live/preview")
    async def api_hlm_live_preview_get(
        user: dict = Depends(require_auth),
        symbol: str = Query(...),
        hedge_setup_id: str = Query(""),
        finalize: str = Query("light"),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_get

        try:
            return live_get(
                {"symbol": symbol, "hedge_setup_id": hedge_setup_id, "finalize": finalize},
                session=get_workspace(),
            )
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.post("/api/research/hlm/live/preview/sync")
    async def api_hlm_live_preview_sync(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_preview_sync

        try:
            return live_preview_sync(body, session=get_workspace())
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.post("/api/research/hlm/live/close_rest/trigger_preview")
    async def api_hlm_live_close_rest_trigger_preview(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_close_rest_trigger_preview

        try:
            return live_close_rest_trigger_preview(body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.post("/api/research/hlm/live/preview/validate")
    async def api_hlm_live_preview_validate(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_validate

        try:
            return live_validate(body, session=get_workspace())
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))

    @router.post("/api/research/hlm/live/preview/update")
    async def api_hlm_live_preview_update(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_update

        try:
            return live_update(get_workspace(), body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.post("/api/research/hlm/live/preview/discard")
    async def api_hlm_live_preview_discard(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_discard

        try:
            return live_discard(body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))

    @router.post("/api/research/hlm/live/preview/safe-reset-setup")
    async def api_hlm_live_preview_safe_reset_setup(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_safe_reset_setup

        try:
            return live_safe_reset_setup(get_workspace(), body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_safe_reset_blocked", str(exc))

    @router.get("/api/research/hlm/execution-trace/config")
    async def api_hlm_execution_trace_config(user: dict = Depends(require_auth)):
        from .hlm_execution_trace_v1 import execution_trace_mode, new_trace_id, trace_metrics_snapshot

        return {
            "ok": True,
            "mode": execution_trace_mode(),
            "trace_id": new_trace_id(),
            "metrics": trace_metrics_snapshot(),
        }

    @router.post("/api/research/hlm/execution-trace/ingest")
    async def api_hlm_execution_trace_ingest(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_execution_trace_v1 import trace_ingest_frontend_batch
        from .hlm_test_isolation_v1 import HlmTestProductionWriteForbidden

        try:
            return trace_ingest_frontend_batch(body if isinstance(body, dict) else {})
        except HlmTestProductionWriteForbidden as exc:
            return _error(403, "hlm_state_write_forbidden", str(exc))

    @router.post("/api/research/hlm/live/preview/drag")
    async def api_hlm_live_preview_drag(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from fastapi.responses import JSONResponse

        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_execution_trace_v1 import trace_api_roundtrip
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_drag

        try:
            out = trace_api_roundtrip(
                endpoint="POST /api/research/hlm/live/preview/drag",
                body=body,
                fn=lambda: live_drag(get_workspace(), body),
            )
            try:
                from .hlm_live_chart_sync_obs_v1 import obs_chart_preview_drag_server_outcome

                http_st = 400 if out.get("chart_rollback") and out.get("ok") is False else 200
                obs_chart_preview_drag_server_outcome(body=body, result=out, http_status=http_st)
            except Exception:
                pass
            if out.get("chart_rollback") and out.get("ok") is False:
                return JSONResponse(out, status_code=400)
            return out
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            from .hlm_live_drawing_ref_v1 import drag_revert_price_hint, drag_request_sim_drawing_id
            from .hlm_live_service_v1 import resolve_live_setup_id
            from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

            detail: dict[str, Any] = {
                "success": False,
                "ok": False,
                "error": "hlm_live_validation",
                "message": str(exc),
                "chart_rollback": True,
            }
            try:
                sym = str(body.get("symbol") or "").upper()
                sid = resolve_live_setup_id(body, sym)
                preview = load_preview(sym, sid, root=resolve_live_preview_dir())
                ws = get_workspace()
                if preview:
                    detail["sim_drawing_id"] = drag_request_sim_drawing_id(body) or None
                    rev_px = drag_revert_price_hint(preview, body=body, session=ws)
                    if rev_px is not None:
                        detail["revert_price"] = rev_px
                    detail["preview_revision"] = preview.get("revision")
            except Exception:
                pass
            try:
                from .hlm_live_chart_sync_obs_v1 import obs_chart_preview_drag_server_outcome

                obs_chart_preview_drag_server_outcome(
                    body=body,
                    validation_detail=detail,
                    http_status=400,
                )
            except Exception:
                pass
            return JSONResponse(detail, status_code=400)

    @router.post("/api/research/hlm/live/prepare/orders")
    async def api_hlm_live_prepare_orders(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_execution_trace_v1 import trace_api_roundtrip
        from .hlm_live_service_v1 import live_reprepare_orders

        try:
            return trace_api_roundtrip(
                endpoint="POST /api/research/hlm/live/prepare/orders",
                body=body,
                fn=lambda: live_reprepare_orders(body),
            )
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.post("/api/research/hlm/live/real/preflight")
    async def api_hlm_live_real_preflight(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLiveExecutionForbidden, HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_real_preflight

        try:
            return live_real_preflight(body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmLiveExecutionForbidden as exc:
            return _error(403, "hlm_live_execution_forbidden", str(exc))

    @router.post("/api/research/hlm/live/real/line/submit")
    async def api_hlm_live_real_line_submit(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_execution_trace_v1 import trace_api_roundtrip
        from .hlm_live_service_v1 import live_real_line_submit

        try:
            return trace_api_roundtrip(
                endpoint="POST /api/research/hlm/live/real/line/submit",
                body=body,
                fn=lambda: live_real_line_submit(body),
            )
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.post("/api/research/hlm/live/real/line/cancel")
    async def api_hlm_live_real_line_cancel(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_http_request_timing_v1 import http_request_timing_scope
        from .hlm_live_service_v1 import live_real_line_cancel

        corr = str(body.get("correlation_id") or body.get("live_line_ref") or "")
        try:
            with http_request_timing_scope(
                endpoint="POST /api/research/hlm/live/real/line/cancel", correlation_id=corr
            ) as http_t:
                out = live_real_line_cancel(body)
                if isinstance(out, dict):
                    out["http_request_timing"] = http_t.to_dict()
                return out
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))

    @router.post("/api/research/hlm/live/real/audit/tail")
    async def api_hlm_live_real_audit_tail(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_real_audit_tail

        try:
            return live_real_audit_tail(body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))

    @router.post("/api/research/hlm/live/real/state")
    async def api_hlm_live_real_state(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_real_state

        try:
            return live_real_state(body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))

    @router.get("/api/research/hlm/state-events/stream")
    async def api_hlm_dashboard_state_events_stream(
        request: Request,
        user: dict = Depends(require_auth),
    ):
        from .hlm_dashboard_state_events_v1 import (
            iter_dashboard_state_sse,
            register_dashboard_state_events_client,
            unregister_dashboard_state_events_client,
        )

        client_queue = register_dashboard_state_events_client()

        async def event_gen():
            try:
                async for chunk in iter_dashboard_state_sse(request, client_queue):
                    yield chunk
            finally:
                unregister_dashboard_state_events_client(client_queue)

        return StreamingResponse(event_gen(), media_type="text/event-stream")

    @router.post("/api/research/hlm/entry/drag/frontend-audit")
    async def api_hlm_entry_drag_frontend_audit(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_entry_drag_frontend_audit_v1 import ingest_frontend_drag_audit

        try:
            return ingest_frontend_drag_audit(body)
        except Exception as exc:
            from .hlm_test_isolation_v1 import HlmTestProductionWriteForbidden

            if isinstance(exc, HlmTestProductionWriteForbidden):
                return _error(403, "hlm_state_write_forbidden", str(exc))
            raise

    @router.post("/api/research/hlm/live/real/entry/amend")
    async def api_hlm_live_real_entry_amend(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_real_entry_amend

        try:
            return live_real_entry_amend(body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_validation_error", str(exc))

    @router.post("/api/research/hlm/live/real/chart/assign")
    async def api_hlm_live_real_chart_assign(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_real_chart_assign

        try:
            return live_real_chart_assign(get_workspace(), body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))
        except HlmHedgeValidationError as exc:
            return _error(400, "hlm_live_validation", str(exc))
        except Exception as exc:
            from .hlm_live_gate_v1 import HlmLiveExecutionForbidden

            if isinstance(exc, HlmLiveExecutionForbidden):
                return _error(403, "hlm_live_execution_forbidden", str(exc))
            raise

    @router.post("/api/research/hlm/live/real/chart/clear")
    async def api_hlm_live_real_chart_clear(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_live_service_v1 import live_real_chart_clear

        try:
            return live_real_chart_clear(body)
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))

    @router.post("/api/research/hlm/live/start")
    async def api_hlm_live_start(
        user: dict = Depends(require_auth),
        body: dict[str, Any] = Body(default_factory=dict),
    ):
        from .hlm_live_gate_v1 import HlmLivePreviewDisabled
        from .hlm_http_request_timing_v1 import http_request_timing_scope
        from .hlm_live_service_v1 import live_start

        corr = str(body.get("correlation_id") or body.get("symbol") or "")
        try:
            from .hlm_execution_trace_v1 import trace_api_roundtrip

            with http_request_timing_scope(
                endpoint="POST /api/research/hlm/live/start", correlation_id=corr
            ) as http_t:
                out = await asyncio.to_thread(
                    trace_api_roundtrip,
                    endpoint="POST /api/research/hlm/live/start",
                    body=body,
                    fn=lambda: live_start(body),
                )
                exchange_ok = bool(out.get("ok")) and (
                    bool(out.get("real_session_active")) or bool(out.get("pending_entry_session_active"))
                )
                payload = {
                    "success": exchange_ok,
                    "http_ok": True,
                    "exchange_success": exchange_ok,
                    **out,
                    "http_request_timing": http_t.to_dict(),
                }
                return payload
        except HlmLivePreviewDisabled as exc:
            return _error(403, "hlm_live_preview_disabled", str(exc))

    return router
