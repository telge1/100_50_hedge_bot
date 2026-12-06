# HLM — Prepared drawing + preview lifecycle sync — fix report

**Status:** `HLM_PREPARED_DRAWING_PREVIEW_LIFECYCLE_SYNC_FIXED`  
**Date:** 2026-12-06 (UTC)  
**Audit basis:** `bf07b8e1` (`HLM_PREVIEW_LINE_NOT_FOUND_AFTER_REAL_CYCLE_AUDITED`)  
**Production (unchanged):** MainPID `3064596` — **no deploy / no restart in this change**

**Constraints honored:** `HLM_AUDIT_READ_ONLY=1` and `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` in isolated tests; no exchange writes; no production drawing/state edits.

---

## Executive summary

| # | Issue | Fix |
|---|--------|-----|
| 1 | `initial_long_tp` drag → `preview line not found` (excluded from `action_lines`) | `resolve_preview_drag_target` + dedicated drag branch updates `strategy.initial_long_tp_price`, chart hline, preview persist; no fake `action_lines` row |
| 2 | Post-flat prepared hedge drags overwritten by blind rebind | Prepared drags call `finalize_preview_from_session(..., rebind_chart_lines=False)` and `assess_preview_sync` after drag |
| 3 | Rejected drag left chart geometry stale | API 400 uses `drag_revert_price_hint` + `sim_drawing_id`; JS `rollbackHedgePreviewDragChart` |
| 4 | SIM `pending_entry` 400 vs preview 500 | `sync_sim_lab_pending_entry_from_strategy` on canonical `live_prepare` patch (`d8ab3c6f` completed) |
| 5–6 | Close rest + ladder | Unchanged formula / `INVALID_HEDGE_TRIGGER_LADDER` validation after each successful price change |

---

## Root causes (from audit → code)

1. **`preview/drag` only indexed `action_lines`.** `initial_long_tp` is in `PREVIEW_ACTION_LINE_EXCLUDED_ACTIONS`; price lives on `strategy.initial_long_tp_price` (`5bdf0512`).
2. **Finalize rebind** could rewrite operator-confirmed line prices from stale fingerprints after REAL→SIM release.
3. **400 handler** assumed every drag target was an `action_lines` row for revert metadata.
4. **Prepare qty patch** updated preview/order plan but not an existing SIM lab `pending_entry` bundle.

---

## Code touchpoints

- `hlm_live_drawing_ref_v1.py` — `resolve_preview_drag_target`, `drag_revert_price_hint`, unknown drawing → `preview line not found`
- `hlm_live_preview_drag_v1.py` — `initial_long_tp` branch; prepared-mode finalize without chart rebind
- `hlm_live_preview_sync_v1.py` — `apply_initial_long_tp_drag_to_preview`, `sync_sim_lab_pending_entry_from_strategy`
- `api.py` — drag reject payload for rollback
- `research_charts.js` — chart rollback on reject
- Tests: `test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py`, `test_hlm_prepare_entry_qty_sync_v1.py` (extended)

---

## Lifecycle regression evidence

**Command:**

```bash
bash hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh \
  "$(pwd)" prepared_lifecycle_sync_fix /tmp/hlm_regression_prepared_lifecycle.txt
```

**Result:** `230 passed`, `8 deselected`, isolated env, ~15s (2026-12-06).

**New module coverage (3 tests):**

- `initial_long_tp` drag target resolution + successful drag + missing-id error
- **3×** isolated cycle: PREPARED → stale REAL hedge metadata → flat reconcile → ownership release → hedge open / partial / re-hedge / initial TP drags → qty 400→500 SIM sync → close rest from hedge open `0.04662` → offset `0.3` → trigger preview `0.04648`
- Prepare qty sync with pre-existing SIM `pending_entry`

---

## Operator acceptance criteria (post-deploy, not run here)

After approved deploy only: repeat browser flow from audit — same drawing IDs, three prepared cycles, reload, rollback on forced invalid drag.

---

## References

- Audit: `hedge_line_manager_v1/reports/HLM_PREVIEW_LINE_NOT_FOUND_AFTER_REAL_CYCLE_AUDITED.md`
- Entry qty sync: commit `d8ab3c6f`
- Preview sync / exclusions: `5bdf0512`