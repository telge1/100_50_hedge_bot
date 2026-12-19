# HLM V2 TG20 baseline restoration — dev verified checkpoint

| Field | Value |
|-------|-------|
| Incident baseline (production RCA) | `88f23e4e` |
| Pre-change canonical HEAD | `2817d3f1` |
| Working references | `9cb5becb`, `b6240277` |
| Rollback tag (pre-change) | `recovery-pre-hlm-tg20-baseline-restoration-20261219T1745Z` → `2817d3f1` |
| Verification tag | `HLM_V2_TG20_BASELINE_RESTORATION_DEV_VERIFIED_20261219` |
| Deploy / restart | **None** (assignment STOP) |

## Corrections (smallest root-cause restoration)

1. **Partial TP / Re-Hedge collect** — restore `9cb5becb` binding-only `sim_hline_suppressed` semantics; keep UI-2 `initial_long_tp_drawing_retired` and execution-order terminal retirement.
2. **LIVE lane on chart assign** — `assign_hedge_action(..., drawing_lane="live")` inside `merge_drawing_assign_into_preview` before `FINALIZE_SYNC` rebind (unchanged).
3. **Canonical rebind** — unchanged; preview persistence verified by regression (steps 1–2 sufficient).
4. **LONG market fill** — `representation: position_reference` + `position_qty` from confirmed position authority.
5. **full_hedge validation** — require `hedge_open_50`, `hedge_close_25`, `re_hedge_50`; `entry_only` unchanged.

## Regression

`test_hlm_tg20_baseline_restoration_v1.py` — RESET → sim-lane drawings → LIVE `real_chart_assign` (no pre-stamped LIVE fixtures) → prepare → SYNCED three-legged preview. Fails on `2817d3f1` with `no_preview_line` / collapsed preview; passes after restoration.