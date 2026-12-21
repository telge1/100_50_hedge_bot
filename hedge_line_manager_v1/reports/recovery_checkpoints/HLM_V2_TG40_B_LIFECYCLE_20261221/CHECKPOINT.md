# HLM V2 TG40-B v3 — SHORT SL full fill lifecycle

- **Verified application baseline:** `56020ad6` (TG40-A)
- **Assignment baseline (HEAD):** `c324badf` (TG40 accounting recovery docs only)
- **Mode:** CONTROLLED / ISOLATED DEV ONLY — no deploy, restart, or REAL activation

## Change

After confirmed isolated **HEDGE_FINAL_CLOSE** (SHORT SL full fill) with hedge exposure flat:

1. Cancel obsolete **Close Rest** via existing `plan_close_rest_cancel_for_obsolete_sibling` + `execute_close_rest_cancel_confirmed` (terminal confirmation required).
2. **No** Re-Hedge amend on the same tick when cancel was required (prior-tick sequencing).
3. When Close Rest already terminal, `maybe_rehedge_qty_amend_after_short_flat` amends using `required_rehedge_qty` (e.g. 125→250 for LONG 500).
4. **`force_after_close_rest=False`** at existing call sites so `rehedge_qty_already_target` prevents repeated same-qty POSTs (v3 plan consistency).

## Unchanged

Ownership, strategy math, manual drags, complete-flat cleanup, Re-Hedge calculation module, Zero-Spacing.

## Rollback

Tag `recovery-pre-hlm-v2-tg40-b-lifecycle-20261221T1915Z` → pre-change parent commit.