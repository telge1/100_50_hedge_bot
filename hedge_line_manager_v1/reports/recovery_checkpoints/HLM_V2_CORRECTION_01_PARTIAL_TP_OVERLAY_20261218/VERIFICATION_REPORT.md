# Correction 01 — independent verification report

**Verified:** 2026-12-18 (local, isolated; no production writes, no exchange, no service restart)

## Frozen manifest

- **Check:** All **1038** paths in `source_post.sha256` match production root hashes (before and after checkpoint artifact creation).
- **Result:** PASS (0 mismatches).

## Diff approval

- **Check:** Candidate vs original = exactly one hunk (inverse of `24125a9f` workspace change).
- **Artifact:** `manifests/approved_unified.diff`
- **Result:** PASS

## Syntax / imports

- `python3 -m py_compile` on candidate: **PASS**

## tg10 pre-flat session (isolated assembly)

Session: `pre_flat_position_reconcile_DOGEUSDT*20261218T090140Z`  
Preview: `hlm-dogeusdt-baee881d-live`  
Registry mocked to `hlm-dogeusdt-baee881d` (incident-aligned).

| Check | Before (original logic) | After (candidate logic) |
|-------|-------------------------|-------------------------|
| `hedge_close_25_real` canonical | Absent | Present |
| Order id | — | `a8c62c95-1e46-4532-a547-6ac05104a34f` |
| Trigger price | — | `0.04562` |
| `re_hedge_real` row | Unchanged | Unchanged (`b722684a-…`, `0.04542`) |
| Double `append_real_partial_tp_overlay` | — | **1** canonical id |

**Metadata:** `draggable: false` in this offline run (native amend gate/env not armed in verification shell); order id and `hlm_exit_kind` match session bind. No amend or exchange code paths executed.

**Hedge open:** Builder returns `None` for pre-flat backup (`HEDGE_FILLED`); before/after identical (absent). Not a regression from this hunk.

## Regression tests (production dependencies, frozen tree)

```
dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py
dashboard/research_charts/tests/test_hlm_separation_p3_canonical_real_exit_overlays_v1.py
```

**Result:** **19 passed**, 0 failed (baseline failures elsewhere not in scope).

## SIM behavior

Production `sim_mode_enabled()` false in verification shell → only workspace partial append when candidate deployed. Double-append dedupe verified via duplicate `append_real_partial_tp_overlay` calls (still one canonical row). Pre-24125a9f SIM dual-path behavior unchanged in source architecture.