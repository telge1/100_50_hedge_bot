# HLM_V2_TG50_FUNCTIONAL_FIX — DEV_VERIFIED finalization summary

**Protocols:** Global V1.0.2 · HLM Master V5 · **CONTROLLED** / **DEV_VERIFIED_FINALIZATION** / **NO_FUNCTIONAL_CHANGES**  
**RCA / comparison baseline (R1):** `f35a099db510774a292ea005adab1f8a8f0f998c`  
**Independent QA:** `HLM_V2_TG50_FUNCTIONAL_FIX_DEV_VERIFIED`  
**Date (UTC):** 2026-12-23

## Five functional TG50 corrections (vs R1)

1. **Unified push overlay shape** — SSE `order_map` rows use `type: "line"`, `kind: "horizontal"` (iframe-renderable).
2. **Market entry from `canonical_projection`** — create/update `long_market_fill_real` (and short entry kind) from confirmed `primary_entry`; no artificial trigger price.
3. **Overlay fetch generation** — remove spurious per-refresh generation bumps in `hlm_hedge_manager_v1.js` (semantic bumps only).
4. **Initial TP stale-revision rebase** — bounded one resend after successful stale recovery in `dispatchHlmLivePreviewDrag` (`stale_rebase_applied`).
5. **Trace observability (logging only)** — extend `NORMAL_EVENT_TYPES` in `hlm_execution_trace_obs_v1.py` for overlay refresh diag; `duration_ms` on overlay refresh completion in `research_charts.js`.

**Verified runtime diff vs R1:** 3 files, **+203 / −5** lines (`research_charts.js`, `hlm_hedge_manager_v1.js`, `hlm_execution_trace_obs_v1.py`).

## Successful automated tests (finalization re-run)

### Node (6 suites)

| Suite |
|-------|
| `dashboard/tests/test_hlm_direct_state_push_canonical_overlay_id_v1.js` |
| `dashboard/tests/test_hlm_tg50_entry_projection_push_v1.js` |
| `dashboard/tests/test_hlm_tg50_overlay_fetch_generation_v1.js` |
| `dashboard/tests/test_hlm_tg50_pushed_overlay_iframe_render_v1.js` |
| `dashboard/tests/test_hlm_tg50_preview_drag_stale_rebase_v1.js` |
| `dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js` |

### Pytest (9 tests, 2 modules — regression gate)

| Module | Result |
|--------|--------|
| `dashboard/research_charts/tests/test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py` | PASS |
| `dashboard/research_charts/tests/test_hlm_dashboard_state_events_v1.py` | PASS |

## Revised acceptance scope

| Item | Status |
|------|--------|
| Unit / offline functional tests | **DEV_VERIFIED** |
| Browser E2E (P6B harness) | **NOT COMPLETE** — `HLM_V2_TG50_BROWSER_ACCEPTANCE_BLOCKED` |
| Live operator acceptance | **PENDING** |
| Hedge `label_text` on pure SSE push | **Known gap** — poll/server enriches; push row lacks `label_text` (documented in `01_TG50_*_PLAN.md`, not in this commit) |

## Out of commit scope

See `HARNESS_WORK_UNCOMMITTED.md` (harness `.mjs` only).

STOP — no further implementation in this assignment.