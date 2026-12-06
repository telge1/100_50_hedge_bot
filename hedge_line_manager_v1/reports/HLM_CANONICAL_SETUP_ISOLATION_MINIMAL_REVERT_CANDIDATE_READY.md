# HLM_CANONICAL_SETUP_ISOLATION_MINIMAL_REVERT_CANDIDATE_READY

**Target status:** `HLM_CANONICAL_SETUP_ISOLATION_MINIMAL_REVERT_CANDIDATE_READY`  
**Audit accepted:** `931cc728` — duplicate preview action lines regression  
**Production:** MainPID **3072276** (unchanged; no deploy in this change set)

## Minimal revert (not full `0900af21`)

| Path | Change |
|------|--------|
| `hlm_live_preview_drag_v1.py` | Removed `rebind_chart_lines=False` on prepared/real-off drag finalize; removed `schedule_full_validate` after prepared drag |
| `research_charts.js` | `rollbackHedgePreviewDragChart` no longer patches real exit overlay when `drawingId` is set |
| **Retained** from `0900af21` | `initial_long_tp` drag, `resolve_preview_drag_target`, prepare qty → SIM `pending_entry` sync |

## Canonical setup isolation

| Component | Behavior |
|-----------|----------|
| `collect_sim_hlines(..., active_setup_id=)` | Same visibility rule as `list_hedge_lines` |
| `build_action_lines_from_chart` / fingerprint / assess | Use preview `hedge_setup_id` |
| `_live_line_ref_for_action` | Prefer match on `sim_drawing_id`; single-action fallback only |
| `resolve_preview_line` | `sim_drawing_id` resolves before `live_line_ref` |
| `resolve_preview_drag_target` | Reject drawings whose `hedge_setup_id` ≠ preview |

## Tests

| Asset | Purpose |
|-------|---------|
| `test_hlm_canonical_setup_isolation_minimal_revert_v1.py` | 7 hlines / dual setup, polluted preview fixture, drag + rebind, regression monkeypatch |
| `tests/fixtures/hlm_canonical_setup_isolation_v1/` | Sanitized audit JSON (rev 216 / 226, SIM qty 400) |
| `hlm_canonical_setup_isolation_browser_e2e.mjs` | Playwright + COLS harness, dual setup, multi-drag, qty 400→500, reload |

## Regression bundle

`hlm_run_regression_bundle.sh` includes the new module (230+ tests, browser e2e excluded via `-k`).

## Production recovery

See `HLM_CANONICAL_SETUP_ISOLATION_PRODUCTION_RECOVERY_PLAN.md` — operator sign-off table only; no auto-restore.

## Verify locally

```bash
cd dashboard
PYTHONPATH=research_charts:.. HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  ../.venv/bin/python -m pytest research_charts/tests/test_hlm_canonical_setup_isolation_minimal_revert_v1.py -q

node hedge_line_manager_v1/tools/hlm_canonical_setup_isolation_browser_e2e.mjs
```

## Gates

- `HLM_AUDIT_READ_ONLY=1` / `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` respected in tests  
- No production state writes, exchange writes, restart, or reset in this candidate