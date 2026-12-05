# HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_FIXED

**Status:** `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_FIXED`  
**Prior audit:** `HLM_DRAWING_OWNERSHIP_REGRESSION_AFTER_REAL_CYCLE_AUDITED`  
**Reference:** commit `5d9492da` (ownership release lifecycle)

## Root cause (accepted)

1. Flat reconcile set `real_session_active=false` in memory but called drawing release **before** persisting session JSON.
2. `assess_stale_real_hedge_drawing_release` used `real_session_active(sym,sid)` (**disk reload**) → blocked with `real_session_active` while flat release ran.
3. Post-flat UI `real/state` **light poll** (`worker_tick: false`) never invoked `maybe_repair_stale_real_hedge_drawings`.

## Fix (minimal, same architecture)

| Area | Change |
|------|--------|
| **Persist order** | `reconcile_flat_position_lifecycle_session`: persist session + preview, then `_release_stale_hedge_drawings_after_flat_persist`. |
| **Session authority** | `session_real_session_active()` — in-memory `session["real_session_active"]` wins over disk. |
| **Both hedge lines** | Release iterates `hedge_open_50` + `hedge_close_25` preview lines (deduped); partial-TP REAL bind on same `sim_drawing_id` covered. |
| **Light recovery** | `maybe_repair_stale_real_hedge_drawings_light` + hook in `_live_real_state_light` (cached flat proof, terminal history only when stale drawings exist). |
| **Worker safety** | Post-flat `maybe_repair_stale_real_hedge_drawings_light` after autonomous flat reconcile (interrupt between persist and release). |

## Lifecycle test evidence

`test_hlm_drawing_ownership_persistence_lifecycle_v1.py`:

- Flat reconcile with **disk still `real_session_active=true`** (monkeypatch) → release succeeds after persist.
- **3× full cycle:** REAL bind → flat → release **both** drawings → prepared `preview/drag` → chart/preview/drawing price match.
- Light repair after simulated interrupt (flat session, stale `HLM_REAL` drawings).
- Active REAL session / `order_not_terminal_confirmed` remain blocked.
- `_live_real_state_light` invokes repair when stale drawings present.

## Regression

```bash
cd dashboard
env -u HLM_HEDGE_EXECUTION_ENABLED \
  POOLS_OB_DELTA_BOT_ROOT=... \
  HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  PYTHONPATH=research_charts:.. python3 -m pytest \
  …mandatory H1 bundle… \
  research_charts/tests/test_hlm_drawing_ownership_persistence_lifecycle_v1.py \
  -k "not test_selected_pytest_modules and not browser_e2e" -q
```

**Result:** **185 passed**, 8 deselected (log: `/tmp/hlm_regression_ownership_persist_fix.txt`).

## Production note

- **No restart** in this change set (per operator policy).
- Stale prod drawing `d-6b9d95c75afa` repairs on next deploy + `real/state` light poll or post-flat worker path (fail-closed terminal proof unchanged).
- `HLM_PARTIAL_TP_NATIVE_AMEND=1` unchanged; hedge create / native amend paths untouched.