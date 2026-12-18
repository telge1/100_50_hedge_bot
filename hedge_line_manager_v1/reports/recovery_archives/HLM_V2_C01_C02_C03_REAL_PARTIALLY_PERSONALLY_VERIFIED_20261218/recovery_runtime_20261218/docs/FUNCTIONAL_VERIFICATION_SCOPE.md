# Functional verification scope (partial — not global baseline)

**Operator confirmation (2026-12-18):** Normal REAL trading flow and native order dragging work, with **occasional performance delays**.

## Personally confirmed (scoped)

- Normal REAL trading flow (after C01–C03 deploy)
- Hedge Open
- Partial TP chart visibility
- Re-Hedge chart visibility
- Native order dragging

## Runtime evidence (read-only trace analysis — Agent 1 style)

Primary report:

`research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_REAL_TRACE_ANALYSIS_20261218.md`

Evidence bundle:

`research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_TRACE_SLICE_20261218/`

Representative session: DOGEUSDT, `trade_generation` **11**, REAL START `2026-12-18T11:43:56Z`.

| Correction | Evidence in latest REAL test |
|------------|------------------------------|
| C01 — `workspace_session.py` | Partial-TP `overlay_delivery` exercised |
| C02 — `research_charts.js` uncertain-amend branch | **Not exercised** — native amendments confirmed only |
| C03 — `hlm_hedge_manager_v1.js` | Active-session refresh exercised (`live_drag_ui_lock` / stale fetch generation skips) |

## Limitations (binding)

- Occasional performance delays remain
- C02 uncertain-amend path not exercised in latest REAL test
- Manual external position closure can leave stale disk session; investigation deferred
- Full lifecycle coverage not established
- Production remains **hybrid V1/V2 architecture**
- Post-manual-flat REST vs ledger mismatch observed in trace slice (session persistence topic; not resolved here)

## Classification

Do **not** label this checkpoint **globally** or **fully** functionally verified.

Proposed tag name documents **partial** personal verification with C01–C03 production bytes preserved.