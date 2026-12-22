# Chart Performance P3 (drag-end overlay retry R3) — Independent QA

**Baseline:** `def7416f` · **Branch:** `feature/hlm-v2-chart-performance-refresh-dev`  
**Assignment:** `HLM_V2_CHART_PERFORMANCE_P3_R3_CORRECTION` → technical QA passed  
**Mode:** CONTROLLED · DEV_ONLY · archive review only (no checkout mutation by QA)

## Defect history

| ID | Issue | Resolution |
|----|-------|------------|
| D1 | Single-slot dropped refresh; BTC overwrote DOGE | Per-symbol map `_realOverlayRefreshDroppedKeys` (R2) |
| D2 | Map entry cleared on retry **schedule**; debounce replace lost symbol | Clear on **dispatch** via `clearProductiveOverlayRefreshDropped` (R3) |

## Productive-function verification

- Drop during drag (schedule + dispatch paths) stores symbol once; coalesces same symbol.
- After drag: `maybeRetryProductiveOverlayRefreshAfterDrag` schedules one symbol per 1s poll tick via P1 `scheduleProductiveOverlayRefresh` (`caller: drag_end_retry`).
- R3: retry does **not** delete map entry before schedule; pending debounce for same symbol skips redundant reschedule (`_realOverlayRefreshPendingKey`).
- Successful symbol dispatch clears only that symbol’s dropped entry (regular refresh counts).
- DOGE queued + BTC debounce replace → DOGE remains until DOGE dispatch (node harness T4).

## Regression (executed on candidate)

```text
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js  PASS
node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js    PASS
node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js PASS
```

## Authority / scope guards (diff inspection)

- No `worker_tick`, no new timers beyond existing 1s `ensureRealPoll` hook.
- Amend/drag/generation/clear backend paths untouched.
- Symbol-scoped overlay only (no all-panes fallback).

## Verdict

**P3 technical QA PASS** — criteria 1–8 satisfied after R3.  
Browser / pool acceptance remains **PENDING** (unchanged vs P1/P2).