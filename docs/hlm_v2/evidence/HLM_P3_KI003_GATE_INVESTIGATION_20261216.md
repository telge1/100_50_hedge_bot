# P3 `test_close_rest_ki003_blocked` gate investigation (2026-12-16)

## Commits compared

| Ref | Role |
|-----|------|
| `0bc51292` | Personally verified V1 REAL functional baseline |
| `7abcb168` | Pre chart-sync V2 candidate |
| `1da8dfe0` | Chart sync QA delta |

## Finding: **test fixture / operator environment — not trading-logic regression**

### Expected contract

`hedge_close_rest` preparation with **V1 user policy OFF** must surface `KI-003` via `resolve_action_qty` (`KI-003_blocked`, blockers `["KI-003"]`) before hedge-leg checks.

### Observed failure

`prepared_orders` row error `no_hedge_leg` → `v1_user_policy_enabled()` was **True** during the test, so qty resolution reached the hedge-leg branch (mock P5B path).

### Root cause

- `v1_user_policy_enabled()` is true when `HLM_LIVE_V1_POLICY=1` **or** `HLM_LIVE_MOCK_EXECUTION=1`.
- Production/operator shells and gate runners often export `HLM_LIVE_V1_POLICY=1` (documented for P5B / coordinator tests).
- `p3_env_base` did not clear `HLM_LIVE_V1_POLICY`; it only isolated mock execution in some revisions.
- With policy ON and exchange snapshot `short_qty=0`, **`no_hedge_leg` is correct production behavior** — not a Close Rest policy veto.

### Baseline check

Same test source exists on `7abcb168` and `0bc51292`; failure reproduces when `HLM_LIVE_V1_POLICY=1` is present in the process environment (independent of chart-sync commits).

### Narrow correction (fixture only)

`test_hlm_live_p3_v1.py` `p3_env_base` now clears both flags and sets `HLM_LIVE_MOCK_EXECUTION=0` so KI-003 policy-off path is deterministic under gated runs.

**No changes** to `hlm_live_qty_state_v1.py` or close-rest trading logic.