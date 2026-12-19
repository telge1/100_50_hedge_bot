# HLM V2 — `full_hedge` leg completeness: START-only vs runtime (2026-12-19)

**Status:** **READY_FOR_PRODUCTION_APPROVAL** (dev verification; no deploy/restart/exchange writes in this assignment)  
**Mode:** CONTROLLED  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5**

| Item | Value |
|------|--------|
| Pre-change baseline | `78db4b87` (TG20 baseline restoration) |
| Pre-change tag | `recovery-pre-hlm-full-hedge-start-runtime-20261219T1805Z` → `78db4b87` |
| Post-change commit | (see `git log -1` on `hlm-v2` after harness commit) |
| Evidence | `VERIFICATION_EVIDENCE.txt` · runner `run_integrated_battery.sh` |

## Item 1 — Productive lifecycle (no STOP RCA)

**Question:** Can `full_hedge` completeness validation block necessary actions during an **active** trade?

**Finding:** **No productive defect.** Leg cardinality (`hedge_open_50`, `hedge_close_25`, `re_hedge_50`) is enforced for **`ready_for_start`** only via `validate_preview_doc` → `validate_hedge_config(..., require_full_hedge_strategy_legs=True)`. Runtime placement (`hedge_auto_placement_allowed`, `process_p1hfg_tick`, worker bridge) continues to call `validate_hedge_config` with **`require_full_hedge_strategy_legs=False`** (structural fields + line refs only), matching pre-restoration runtime behavior and avoiding mid-trade blocks when preview already passed START.

Active REAL chart rebind remains governed by existing `preparation_chart_rebind_forbidden` / `active_real_sync_locked` safety — not expanded in this assignment.

## Code delta (minimal)

- `hlm_live_entry_preparation_v1.validate_hedge_config` — optional `require_full_hedge_strategy_legs` (default **False**).
- `hlm_live_service_v1.validate_preview_doc` — passes **True** for START readiness.
- Test harness: obsolete mock paths (`hlm_live_trigger_guard_v1`), coordinator re-export `normalize_pending_intent`, TG20 connected regression (chart-assigned preview → START → hedge/partial TP/re-hedge submits).

## Mandatory gates

| # | Gate | Result |
|---|------|--------|
| 1 | 115-test (worker OFF) | **115 passed** |
| 2 | Nine-step ×3 (worker ON) | **3/3 passed** |
| 3 | LOG-1 / LOG-2 / LOG-3 | **4 + 11 + 15 passed** |
| 4 | UI-1 / UI-2 / UI-3 | **25 + 21 + 21 passed** |
| 5–6 | Prepared cycles + post-trade | **1 + 8 passed** |
| 7 | Authorized REAL start + clean start + stale PA | **21 passed** |
| 8 | Dynamic BE + native amend | **33 passed** |
| 9 | Order authority subset (-k) | **1 passed** (22 deselected by `-k`, not omission) |
| 9b | TG20 + historical + baseline connected | **12 passed** |
| 9c | Resilience stale/prior_trade | **2 passed** |

**INTEGRATED_GATE_FAIL_FLAG=0**

## Production

**None** authorized here (no `:3000` restart, deployment, or live exchange writes).