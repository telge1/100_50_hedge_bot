# SHORT BE chart drag — minimal functional RCA (READ_ONLY)

**Mode:** CONTROLLED / READ_ONLY_ROOT_CAUSE / DEV_ONLY  
**Candidate:** `a866081e` · Evidence: `/tmp/tg26-short-be-browser-acceptance.json`  
**Worktree state preserved:** uncommitted harness/MJS diff + checkpoint docs (no reset)

## Failure signature

- `simulateHlmExitDragRelease` → `pointer_down_failed`
- `simulateHlmExitPointerDown`: `ok: true`, `drag_started: false`, `kind` correct (`short_tp` / `long_sl`)
- Same run: LONG `be_exits` legs **PASS** (`long_tp`, `short_sl`)

Interpretation: overlay **is in iframe registry** with correct `hlm_exit_kind`; **`onPointerDown` did not attach `dragState` to the requested `overlayId`** (missed hit or competing hit).

## LONG vs SHORT — productive path comparison (`a866081e`)

| Layer | LONG legs | SHORT legs | Parity on HEAD |
|-------|-----------|------------|----------------|
| Overlay role / `hlm_exit_kind` | `long_tp`, `short_sl` | `short_tp`, `long_sl` | **Symmetric** in `hlm_exit_overlays_v1.build_exit_overlay_payloads` + `append_real_be_exit_overlays` |
| Chart hit-test / movable | `chart.js` `hitTestHlmExitXY`, `onPointerDown` movable list | same four kinds | **Symmetric** (grep `short_tp` / `long_sl`) |
| Trading drag role | `hlmTradingDragRoleFromPayload` | includes `short_tp`, `long_sl` | **Symmetric** |
| Bridge dispatch | `research_charts.js` exit kind parse + `hlmHandleRealExitLegDrag` | `REAL SHORT TP` / `REAL LONG SL` | **Symmetric** |
| Exit service drag | `hlm_exit_service_v1.handle_exit_chart_event` | `exit_kind in (..., short_tp, long_sl)` | **Symmetric** |
| Backend (no browser) | pytest chain on `a866081e` | `live_real_exit_drag` / chart event tests | **PASS** (prior gate evidence) |

**Conclusion:** No missing SHORT-specific **role binding** in the productive chart → bridge → exit-service chain on `a866081e`. Failure occurs **before** bridge/backend (iframe pointer hit / drag start only).

## Productive asymmetries (not proven as this failure’s cause)

1. **`research_charts.js` `HLM_OPERATOR_SIM_DISPLAY_EXIT_KINDS`** lists `short_sl` (sim-lane fallback) but not `long_tp` / `short_tp` / `long_sl`. Overlays with `owner: HLM_LIVE_REAL` classify as **live** (BE overlays enriched in Python). Host `hlmChartInteractionAllowedForOperatorMode` would block **parent** handling after a successful iframe drag — does **not** explain `drag_started: false`.
2. **SHORT-primary harness seed** (test-only) adds extra composed overlays vs LONG `be_exits` (e.g. `short_entry_real`, `long_market_fill_real`) and still seeds LONG-style `initial_long_tp` drawings — increases chart clutter; hit disambiguation is environment-specific.

## RCA verdict

| Question | Answer |
|----------|--------|
| Missing productive SHORT role wiring? | **No** on `a866081e` (static parity + backend tests). |
| Productive bug ruled out entirely? | **Not definitively** — not reproduced with manual/live pointer; only automation evidence. |
| Primary likely cause | **Harness / synthetic pointer hit-test** (same MJS + chart automation passes LONG; SHORT fails at iframe `drag_started` only). |

## If live operator drag also fails (future, with approval)

- **Where:** `dashboard/static/research_trp/chart.js` — `hitTestHlmExitXY`, `onPointerDown`, `simulateHlmExitPointerDown` / `simulateHlmExitDragRelease`
- **Smallest fix:** disambiguate competing BE grips (same mechanism as LONG when `long_tp`/`short_sl` are close); no new guards/architecture
- **LONG impact:** shared hit-test path — regression mandatory on LONG BE drags

## S2 candidate (`a866081e`)

- Production diff **unchanged** vs assignment baseline.
- Suitable for **controlled live/manual** SHORT BE drag verification; no integration until independent QA.
- Uncommitted test harness work **preserved**, no further harness development per operator STOP.