# HLM V1 — tg21 canonical lifecycle / accounting / projection integration

**Acceptance marker:** `HLM_V1_TG21_CANONICAL_LIFECYCLE_ACCOUNTING_PROJECTION_VERIFIED`  
**Date:** 2026-12-12  
**Pre-integration recovery tag:** `recovery-pre-hlm-tg21-canonical-lifecycle-integration-20261212T1418Z` → `9b5337f4`  
**Post-verification tag:** `recovery-hlm-tg21-canonical-lifecycle-accounting-projection-verified-20261212T1419Z` → `599d08ef`  
**Functional commit:** `599d08ef`  
**Source candidate (not merged):** `4bcf1f15` @ `hlm-real-chart-sync-long-exit-cleanup`  
**Production functional baseline (unchanged):** `7076c08a` — no deploy/restart in this scope

## Scoped integration (not branch merge)

Canonical `9b5337f4` already contained the large tg21 lifecycle modules from the integration line. This task ports the **remaining delta** from `4bcf1f15` (scoped field port, no divergent-branch module replacement):

| Area | Runtime modules touched |
|------|-------------------------|
| Generation isolation | `hlm_central_state_snapshot_v1.py`, `hlm_live_real_clean_start_v1.py`, `hlm_exit_phase_v1.py`, `hlm_order_exchange_lifecycle_integration_v1.py`, `hlm_live_real_worker_bridge_v1.py` |
| Accounting gate convergence | `hlm_execution_accounting_gate_convergence_v1.py` (new), `hlm_position_authority_integration_v1.py`, `hlm_central_post_fill_reconcile_v1.py`, `hlm_live_real_store_v1.py` |
| Partial TP projection | `hlm_hedge_panel_status_v1.py`, `hlm_live_preview_sync_v1.py` |

**Prior six-vs-nine module report resolved:** divergent commit `4bcf1f15` listed 10 files at pick time; canonical HEAD already included the heavy `hlm_live_real_worker_bridge_v1.py` / lifecycle integration bodies. This delivery integrates **11 runtime paths** (delta + projection), preserving verified canonical corrections (Cross-Lock fee `7076c08a`, Order/Position Authority, Close Rest deferral, native amend guard, enforcement `96f16331`, etc.).

## Focused verification

`dashboard/research_charts/tests/test_hlm_tg21_lifecycle_accounting_gate_v1.py` — **9 passed** (original six tg21 scenarios plus phase C dynamic BE, panel/preview projection, same-generation restart hydration).

## Replay economics (canonical fake transport planners)

| Phase | Combined BE | DL-007 long TP | DL-007 short SL |
|-------|-------------|----------------|-----------------|
| B (500L / 250S) | `0.04807827` | `0.04809` | `0.04807` |
| C (500L / 125S after partial TP) | `0.04798747` | (planner) | (planner) |

Initial LONG TP planner: `takeProfit` `0.04790` on physical index `1` (phase A test).

## Chart stale drawing

Stale preview line `trigger_price_exchange=0.04770` with order_map `confirmed_trigger_price=0.04777` and `Filled` status is corrected in `merge_confirmed_exchange_metadata_on_action_lines` (FILLED disarms line; confirmed trigger overwrites preview).

## Production

No byte-deploy, restart, configuration, session, or ledger mutation. Manifest: `deploy_runtime.sha256` in this checkpoint (candidate bytes only).