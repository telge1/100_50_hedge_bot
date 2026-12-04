# HLM COLS V1 — Development Progress

**Binding scope:** `HLM_COLS_V1_SIMPLIFIED_SCOPE.md`  
**Branch:** `feature/hlm-cols-v1-consolidated-chart-order-lines`  
**Status:** `HLM_COLS_V1_SIMPLE_STABLE_FAST_CANDIDATE_READY` (2026-12-04)

## Milestones

| Tag / artefact | Commit | Notes |
|----------------|--------|--------|
| `HLM_COLS_V1_SIMPLIFIED_SCOPE_FROZEN` | `45970a7b` | Scope reduction; overlay scheduler removed |
| `HLM_COLS_V1_SIMPLE_STABLE_FAST_CANDIDATE_READY` | `09231668` | Four-gate verification + H1 regression |

## Delivered (in scope)

- Per-client hline persist + deferred assign (`research_charts.js`, `hlm_hedge_manager_v1.js`)
- Native hedge `triggerPrice` amend path (**`HLM_HEDGE_STOP_NATIVE_AMEND` default OFF** in prod)
- Isolated harness + `cols_v1_simple_browser_e2e.mjs` + pytest wrapper

## Verification summary

See `HLM_COLS_V1_SIMPLE_STABLE_FAST_CANDIDATE_READY.md`.

- COLS pytest slice: 7 passed  
- H1 full regression bundle: 146 passed (guards on, no live writes)

## Not done (explicitly out of scope)

- Production enable of native hedge amend, merge, deploy, restart
- Lock split, SSOT framework, iframe `__HLM_*` sync project, overlay refresh scheduler