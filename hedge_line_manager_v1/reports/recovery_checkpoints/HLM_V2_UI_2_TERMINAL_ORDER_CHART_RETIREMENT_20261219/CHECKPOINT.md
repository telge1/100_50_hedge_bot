# HLM V2 UI-2 — Terminal order chart retirement (2026-12-19)

## Protocol

- **Global Master Development Protocol:** V1.0.2 (CONTROLLED)
- **HLM Master Operating Protocol:** V5 (CONTROLLED)
- **Branch / root:** `hlm-v2` @ `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`
- **Implementation baseline (parent):** `de4b38927c7ccc00b3cc6dcbf21a9208a03f262b` (Agent 1 UI-1C + UI-2A `dc4b4e6c` on canonical line)

## Recovery tags (accurate timeline)

| Tag | Role | Points to |
|-----|------|-----------|
| `recovery-pre-hlm-ui-2-terminal-chart-retirement-20261219T122950Z` | **Pre-change** (created before UI-2 implementation) | `de4b38927` |
| `recovery-hlm-ui-2-terminal-order-chart-retirement-20261219T124000Z` | **Post-change** (this commit) | UI-2 commit SHA |

Do not treat the pre-change tag as post-implementation verification.

## Coordination (Agent 1)

- Preserved on baseline: UI-1C (`hlm_live_real_exit_status_v1.py`, `hlm_live_service_v1.py`), UI-2A worker bridge persist helper, UI-1A/UI-1D prior commits.
- UI-2 stages **only** terminal chart projection modules listed in `assignment_scope.v1` — no Trading Box / `hlm_hedge_manager_v1.js` / worker-bridge persistence changes.

## Objective

Retire obsolete REAL/SIM **execution-order** chart lines after confirmed terminal lifecycle. Preserve and update **exchange-confirmed position** reference lines. Mirror predicates for SHORT_PRIMARY via authoritative `confirmed_position_snapshot` legs.

## Verification matrix (pre-commit)

| Requirement | Evidence |
|-------------|----------|
| Zero confirmed position qty removes position line | `test_zero_confirmed_short_qty_removes_position_line` |
| Historical `hedge_cum_filled_qty` cannot resurrect closed SHORT | `test_stale_cum_fill_does_not_resurrect_closed_short_position` + `_confirmed_snapshot_leg_qty` in `hlm_live_real_be_exit_overlay_v1.py` |
| Pending limit entry ≠ position reference | `overlay_is_pending_limit_entry_order`; `long_limit_real` removed from blind position-kind keep set |
| Filled/cancelled execution lines hidden | hedge / partial TP / re-hedge / close rest builders + `real_execution_overlay_terminal` |
| New-cycle orders visible when lifecycle active | `test_new_partial_tp_after_cycle_not_suppressed_by_old_terminal` |
| LONG_PRIMARY / SHORT_PRIMARY mirror | snapshot `long_qty` / `short_qty` drives position overlays (`test_mirrored_snapshot_*`) |
| Hedge fill: retire trigger only, keep SHORT position | `test_hedge_fill_retires_trigger_line_preserves_short_position` |

## Regression (automated)

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
export PYTHONPATH=.:dashboard
export HLM_LIVE_PREVIEW_ENABLED=1
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1
unset HLM_AUDIT_READ_ONLY HLM_DIAGNOSTIC_READ_ONLY

python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  dashboard/research_charts/tests/test_hlm_ui2a_exit_legs_persistence_v1.py \
  dashboard/research_charts/tests/test_hlm_ui_1c_initial_long_tp_chart_binding_v1.py \
  dashboard/research_charts/tests/test_hlm_ui_1a_pointer_policy_v1.py \
  tests/hlm_v2/test_real_session_store.py \
  -q
# 33 passed (UI-2 suite 12) at checkpoint authoring time
```

UI-1C `test_live_drag_maps_real_cancel_replace_without_hedge_line_cr` requires `HLM_LIVE_PREVIEW_ENABLED=1` (documented preview gate); fails without it — not a UI-2 regression.

## Findings-only — full `sess_doc` persist (out of scope)

Same class as pre-UI-2A wipe risk; **no correction in UI-2:**

| Line (approx.) | Context |
|----------------|---------|
| 315 | WS ingest persist |
| 591 | Post-fill persist |
| 1098 | P1HFG tick persist |
| 1491 | Full-trade closure persist |

Scoped fixes remain UI-2A `_persist_exit_legs_and_applied_revision` only.

## Production

No deploy. No `:3000` restart. No live exchange writes. Automated pass ≠ operator REAL chart acceptance.

## Rollback

Revert UI-2 commit; reset chart modules to `recovery-pre-hlm-ui-2-terminal-chart-retirement-20261219T122950Z` (`de4b38927`).