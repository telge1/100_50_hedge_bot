# HLM V2 — Market Price Independence P1 Regression Baseline

**Status:** `HLM_V2_MARKET_PRICE_INDEPENDENCE_P1_REGRESSION_BASELINE_VERIFIED`  
**Scope:** Test baseline only — **not** full market-price independence.  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Base HEAD (audit):** `6fc93e479e94edb46ffb4aecffb2c77ea9ca36ef`  
**Date:** 2026-12-18  
**P1.1 addendum:** [P1_1_COMPLETION_REPORT.md](./P1_1_COMPLETION_REPORT.md) — status **`BLOCKED`** (worker lock deadlock; 7/784 `tests/hlm_v2` failures).

## Protocol

- Global Master Development Protocol **V1.0.2**
- HLM Master Operating Protocol **V5**
- Mode: **CONTROLLED**
- **No productive code or business-logic changes** in P1.

## Test conditions (isolated / mock)

| Code | Condition |
|------|-----------|
| A | Ticker available (mock `Decimal` last) |
| B | Ticker unavailable (`fetch_linear_last_price_public` → `None`) |
| C | Stale snapshot (`fetched_at` beyond `max_age_sec`) |
| D | Public ticker REST down (same as B for current implementation) |

Private WS + REST position/order mocks remain available in all scenarios.

## New tests (P1)

| File | Role |
|------|------|
| `dashboard/research_charts/tests/test_hlm_market_price_independence_p1_baseline_v1.py` | Characterization matrix for event core vs prepare/guard paths |

## Regression runs (evidence)

| Suite | Result | Notes |
|-------|--------|-------|
| `test_hlm_market_price_independence_p1_baseline_v1.py` | **14 passed** | P1 characterization |
| `test_hlm_p1a_cr_safety_v1.py` + `test_hlm_p1b_lastprice_freshness_v1.py` | **14 passed** | CR / freshness guards (unchanged) |
| `test_post_fill_reconcile_retry_timing.py` | **7 passed** | REST confirm after fill, no ticker |
| `test_accounting_gate_convergence.py` + `test_hedge_calculator.py` + `test_trigger_already_crossed_blocks` | **20 passed** | V2 modular + close-rest crossed |
| **Combined P1 gate command** | **35 passed** | First four rows except partial TP file |
| Full `tests/hlm_v2/` | **Not executed** (operator Gate E waiver / time) | Documented NOT_VERIFIED below |
| `test_hlm_worker_realtime_v1.py` full file | **NOT_VERIFIED** | Run observed >300s stall in batch; isolate in P2 |

**Productive code diff:** `git diff --stat HEAD` empty for tracked files (tests/docs only staged).

## Test matrix (summary)

Legend: **PASS** = works without live ticker in tested path; **MPD** = MARKET_PRICE_DEPENDENT; **REG** = regression; **NV** = NOT_VERIFIED.

| # | Function | A | B | C | D | REST ticker called? | Snapshot? | Blocker (if MPD) | Class | Test reference |
|---|----------|---|---|---|---|---------------------|-----------|------------------|-------|----------------|
| 1 | Entry fill (WS) | PASS | PASS | — | PASS | No | No | — | PASS | `test_p1_worker_entry_fill_pass_without_ticker`; `test_hlm_worker_realtime_v1` (NV full file) |
| 2 | Partial entry fill | PASS | PASS | — | PASS | No | No | — | PASS | Same worker pattern (NV dedicated) |
| 3 | REST position confirm post-fill | PASS | PASS | — | PASS | No | No | — | PASS | `test_post_fill_reconcile_retry_timing.py` |
| 4 | Hedge Open (orchestrator tick) | PASS* | PASS* | — | PASS* | No on snap | No | crossed N/A if `last` None | PASS | `test_p1_hedge_open_crossed_pass_when_last_missing_on_orchestrator_snap` |
| 4b | Hedge Open (conditional prepare) | PASS | MPD | MPD | MPD | Yes if no OM | Yes | `stale_or_missing_last_price` | MPD | `test_p1_hedge_open_prepare_*` |
| 5 | Hedge fill processing | PASS | PASS | — | PASS | No | No | — | PASS | Worker tests (NV e2e) |
| 6 | Combined BE | PASS | PASS | — | PASS | No | No | — | PASS | `test_p1_combined_be_pass_without_mark_price` |
| 7 | Dynamic BE prepare/sync | PASS | PASS | — | PASS | No | No (mark None) | DL-006 inactive | PASS | `test_p1_dynamic_be_prepare_pass_without_mark_price` |
| 8 | Partial TP auto | PASS | PASS | — | PASS | No on hedge tick | No | — | PASS | `test_hlm_p1hfg_initial_hedge_partial_tp_v1` (NV in batch) |
| 8b | Partial TP native amend | MPD | MPD | MPD | MPD | Via preflight | Yes | trigger guard | MPD | `test_hlm_partial_tp_native_amend_v1` (existing) |
| 9 | Rehedging | MPD | PASS† | MPD | MPD† | Yes if no `last_price` arg | Yes | `HEDGE_TRIGGER_ALREADY_CROSSED` / prepare | MPD | `test_p1_rehedge_crossed_*`; `test_hlm_dynamic_rehedge_v1` |
| 10 | Close Rest | MPD | MPD‡ | MPD | MPD | Yes if no override | Yes | `close_rest_trigger_deferred` | MPD | `test_trigger_already_crossed_blocks` |
| 11 | REAL START preflight | PASS§ | MPD | — | MPD | Yes if no bundle ref | Bundle ref | `instrument:reference_price_missing` | MPD | `test_p1_real_start_preflight_*` |
| 12 | Manual line drag | MPD | MPD | MPD | MPD | Yes | Yes | trigger guard | MPD | `test_hlm_prepared_entry_drag_v1` (existing) |
| 13 | Native amend | MPD | MPD | MPD | MPD | Yes | Yes | amend preflights | MPD | `test_hlm_partial_tp_native_amend_v1`, P6 WS tests |
| 14 | Cancel/Replace | MPD | MPD | MPD | MPD | Yes (2s REAL) | Yes | `stale_or_missing_last_price`, `cancel_ok_replace_blocked` | MPD/D | `test_hlm_p1a_cr_safety_v1`, `test_p1_cr_replace_rejected_*` |
| 15 | Remove filled order lines (chart) | NV | NV | NV | NV | Chart path | — | — | NV | `tests/hlm_v2/test_chart_line_*` (not run) |
| 16 | Keep position lines | NV | NV | NV | NV | Chart path | — | — | NV | Chart sync tests not run |

\*Orchestrator `hlm_hedge_execution_v1` snap often has `last_price=None` → crossed check does not block.  
†Without Last, crossed check does not fire; other gates may still block.  
‡Close-rest can pass `last_price` without REST; default path calls `fetch_live_price_snapshot`.  
§With `exchange_bundle.reference_price` and no ticker fetch (`ticker_spy calls == 0`).

## Cancel/Replace mock evidence (P1A + P1 extension)

| Scenario | Expected | Test |
|----------|----------|------|
| Replace rejected after successful cancel | No active hedge; `cancel_ok_replace_blocked` | `test_cancel_ok_replace_failed_no_active_hedge` |
| Stale Last after cancel blocks replace | Protective order cancelled; replace blocked | `test_p1_cr_replace_rejected_after_successful_cancel` |
| CR in flight | Second drag blocked | `test_cr_in_flight_blocks_double_drag` |

## Minimal P2 implementation plan (not authorized)

1. **Phase P2a — Characterization:** Extend P1 tests for items marked NV (chart line lifecycle, worker realtime with per-test timeout).  
2. **Phase P2b — Prepare path:** Operator decision per guard (D vs remove): conditional prepare, amend preflights, rehedge/close-rest crossed checks.  
3. **Phase P2c — Preflight:** Split `reference_price` (display/notional) from worker tick; keep instrument meta REST.  
4. **Regression:** Re-run P1 gate (35+) + full `tests/hlm_v2/` when operator approves runtime budget.  
5. **No new components** — remove or narrow calls to `fetch_live_price_snapshot` only where approved.

## Rollback

Revert commit introducing this checkpoint; baseline behavior unchanged in production sources at `6fc93e47` + test commit only.