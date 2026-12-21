# HLM V2 — Partial TP / Close Rest identity correction (DEV)

- **Baseline:** `c6519af49fd1aa3f2e7f15f80a487ecf4af6b0da`
- **Branch:** `hlm-v2` @ canonical root
- **Operating mode:** CONTROLLED — isolated DEV; **no** production deploy/restart/REAL activation
- **Scope:** Partial TP resolver ownership + `partial_tp_fill_history` deduplication only

## Functional change

1. **`hlm_live_partial_tp_order_resolve_v1`:** `partial_tp_resolve_rejected_order_ids` excludes Close Rest OIDs from strict/relaxed partial-TP resolve using `order_map` + `hedge_lifecycle_p1hfg.close_rest_order_id` (+ order_link_id ownership).
2. **`hlm_live_partial_tp_bind_v1`:** passes `session_doc` into resolver paths.
3. **`partial_tp_reuse.archive_filled_partial_tp_for_reuse`:** skips archive/history append when `order_id` already in `partial_tp_fill_history`.
4. **`hlm_live_exit_order_coordination_v1`:** fill-event history append dedupes by `order_id`.

**Not in scope:** chart/Trading Box redesign, preview persistence, reconcile blanket blocks on `TP_FILLED` / `prior_order_id` / `CLOSE_REST_ACTIVE`.

## Incident reference (TG38 READ_ONLY)

- Wrong bind **2026-12-21T13:00:51Z** — Close Rest OID on partial drawing/row.
- **13:00:05Z screenshot window:** chart traces show **re-hedge overlay** @ 0.04759 and BE skip (`exit_revision_current`); partial row already archived @ 12:59:41. Residual partial **card/line** before 13:00:51 is consistent with **promoted REAL drawing geometry** (unchanged chart price) while `order_map` partial row had no active `order_id` — **not** resolved by identity-only fix without separate chart sync proof.
- **Exchange READ_ONLY (2026-12-21T13:22Z):** flat preflight OK — long/short `0`, open orders `0`. Per-order history REST returned sign errors in this shell (`retCode` 10004); terminal cancel/fill state for TG38 OIDs taken from on-disk trace + pre-flat backup (see `READ_ONLY_REST.md`).

## Verification

| Gate | Result |
|------|--------|
| Canonical dev preflight | PASS |
| Focused `test_hlm_partial_tp_close_rest_identity_v1.py` | 6 passed |
| Mandatory **115-test** battery (worker OFF) | **115 passed** |
| Full integrated battery (nine-step + latency) | FAIL on baseline-equivalent flakes (`test_long_primary_complete_trading_chain_integration_v1` step 6b; P3 latency parametrized) — **not introduced by this diff** (verified on clean `c6519af4` checkout) |

## Rollback

- Recovery tag: `recovery-pre-hlm-partial-tp-close-rest-identity-20261221T1325Z` → post-commit SHA
- Parent baseline: `HLM_V2_BASELINE_C6519AF4_SETUP_OPERATOR_VERIFIED_20261221` → `c6519af4`