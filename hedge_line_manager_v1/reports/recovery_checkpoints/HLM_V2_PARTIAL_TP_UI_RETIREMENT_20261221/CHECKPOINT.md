# HLM V2 — Filled Partial TP UI retirement (DEV)

- **DEV baseline:** `7232140d` (includes Close Rest / partial TP identity fix)
- **Frozen production:** `c6519af4`
- **Commit:** (post-tag SHA below)
- **Mode:** CONTROLLED — no production deploy/restart/REAL

## Scope

Presentation-only filled partial TP retirement:

- `partial_tp_drawing_retired()` — terminal lifecycle + `partial_tp_fill_confirmed` + no active `partial_tp_order_bound`; uses `filter_canonical_suppressed_drawing_overlays` only (not `sim_hline_suppressed` / action_lines collection).
- Trading Box `_archived_filled_partial_tp_row` + lifecycle merge when `order_map` row is archived (`exchange_status` FILLED, no `order_id`).

## Verification

| Gate | Result |
|------|--------|
| `test_hlm_partial_tp_ui_retirement_v1.py` | 4 passed |
| TG36/TG38 partial TP collection regressions | pass |
| UI2 terminal retirement module | pass |
| Mandatory 115-test (worker OFF) | see `battery_run.log` |

## Tags

- Pre-change: `recovery-pre-hlm-partial-tp-ui-retirement-20261221T1335Z` → `7232140d`
- Verified: `HLM_V2_PARTIAL_TP_UI_RETIREMENT_DEV_VERIFIED_20261221`