# HLM V2 — Post-Trade Template Completion (2026-12-19)

## Authority

- **Global Master Development Protocol** V1.0.2
- **HLM Master Operating Protocol** V5 · **CONTROLLED**
- **Branch:** `hlm-v2`
- **Baseline (pre-change):** `9135d31dd2dfd7840ed46f8f962447fbc34414fe`

## Scope delivered

| Goal | Change |
|------|--------|
| **G2** | Archive `terminal_exit_leg_records`, clear obsolete dynamic exit session fields on confirmed-flat release |
| **G3** | Remove all `hedge_close_rest` preview lines; safe workspace access; rebind strategy lines when workspace present |
| **G4** | `initial_long_tp` in `HEDGE_ACTIONS_OWNERSHIP_LIFECYCLE` |
| **G5** | Partial TP / Re-Hedge preview editable when `FLAT_RECONCILE_STATUS` pre-start |
| **G1** | No extra worker reconciliation or poll writer |

## Recovery tags

| Tag | SHA | Role |
|-----|-----|------|
| `recovery-pre-hlm-v2-post-trade-template-completion-20261219T124800Z` | `9135d31d` | Pre-change |
| `recovery-hlm-v2-post-trade-template-completion-20261219T125100Z` | `bde79c66` | Post-change |

## Verification (local)

```bash
PYTHONPATH=src:dashboard:. pytest -q \
  dashboard/research_charts/tests/test_hlm_post_trade_template_completion_v1.py \
  dashboard/research_charts/tests/test_hlm_flat_release_orphan_close_rest_v1.py \
  dashboard/research_charts/tests/test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py::test_three_prepared_cycles_after_flat \
  dashboard/research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py
```

**Note:** `test_hlm_real_drawing_ownership_lifecycle_v1.py::test_release_restores_sim_and_preview_drag` fails on HEAD due to removed `trigger_block_for_last_price` (UI-1B); coordinated with Agent 1, out of this scope.

## Rollback

```bash
git checkout recovery-pre-hlm-v2-post-trade-template-completion-20261219T124800Z
```

No production deploy or exchange writes as part of this checkpoint.