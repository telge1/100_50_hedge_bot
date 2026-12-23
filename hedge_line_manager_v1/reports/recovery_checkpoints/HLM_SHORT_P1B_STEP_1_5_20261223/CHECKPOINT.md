# SHORT P1B Step 1.5 — shared persistence foundation

**Assignment:** `SHORT_P1B_STEP_1_5_SHARED_PERSISTENCE_FOUNDATION`  
**Coordination:** `8266306` (`SHORT_P1B_STEP_1_5_COORDINATION_VERIFIED`)  
**Baseline:** `1afcf152` (R14)  
**LONG port refs:** TG56 `5e6ac3d1` · TG57 `44a27613` · TG58 `38f19a3d` · TG60 conflict `4b670573` (chart only)  
**Status:** `SHORT_P1B_STEP_1_5_SHARED_PERSISTENCE_FOUNDATION_QA_PENDING` — **no** DEV_VERIFIED self-sign

## Production changes (sequential LONG hunks)

| File | LONG parity | Notes |
|------|-------------|--------|
| `hlm_live_real_exit_leg_v1.py` | TG56 @ `5e6ac3d1` | `build_exit_leg_record` / `apply_sync_leg_result` override authority |
| `hlm_live_real_session_v1.py` | TG57 @ `44a27613` | Session projector removal on operator drag persist |
| `hlm_live_real_worker_bridge_v1.py` | TG56+TG57+TG58 → `38f19a3d` | Field-owned snapshots, WS-ingest delta, post-fill owned diff, closure delta, `dynamic_exits_armed` key; SHORT trim (no TG52/TG53 startup-authority/trace hunks) |
| `hlm_live_real_exit_lifecycle_v1.py` | TG55 @ `0017c7c9` (**10 lines**) | `bind_manual_override_meta` exit-leg price alignment — **required** for §5.6 mandatory pytest nodes; not BE planner/overlay scope |

## Tests (ported unchanged from LONG `38f19a3d`)

Five §5.6 files; **8 deferred nodes** not in acceptance (documented in coordination §5.6).

## Preflight

`hlm_canonical_development_preflight_v1.py dev` → **BLOCKED** (`BRANCH_MISMATCH` / `WORKTREE_PATH_MISMATCH`) — expected for isolated `feature/hlm-v2-short-primary-dev` @ SHORT worktree per coordination §5.6.

## Owned-session write audit (bridge)

| Site | Mechanism |
|------|-----------|
| WS ingest early tick | `_persist_ws_ingest_session_delta` (`_WS_INGEST_SESSION_OWNED_KEYS`) |
| Post-fill durable persist | `_persist_owned_session_field_delta` + optional `SESSION_PATCH_UNSET` extras |
| P1HFG tick tail | `_worker_owned_session_patch` field patch only |
| Full-trade closure | `_persist_owned_session_field_delta` (`_CLOSURE_SESSION_OWNED_KEYS`, `unset_removed=True`) |
| Exit legs only | `{"exit_legs": …}` patch (unchanged) |
| Tail worker tick | `hedge_close_25_fill_confirmed` + `worker_last_tick` patch only |
| PA economics recovery | `pa_economics_recovery_session_patch` (pre-existing narrow patch) |

`_P1HFG_WORKER_OWNED_SESSION_KEYS` includes **`dynamic_exits_armed`** (TG58).

## Verification (implementation agent)

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev
export PYTHONPATH="src:$PWD/dashboard:$PWD" HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_LIVE_PREVIEW_ENABLED=1 \
  POOLS_OB_DELTA_BOT_ROOT="$PWD/pools+ob+delta_bot"

# 19 mandatory persistence nodes (§5.6)
python3 -m pytest <19 node IDs>  # 19 passed @ candidate HEAD

# SHORT lineage regression (P1A evidence bundle + P1B Step 0–1)
python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_short_primary_s2_direction_foundation_v1.py \
  dashboard/research_charts/tests/test_hlm_short_primary_s3_entry_initial_hedge_mock_v1.py \
  dashboard/research_charts/tests/test_hlm_short_primary_s3a_ownership_accounting_mock_v1.py \
  dashboard/research_charts/tests/test_hlm_short_primary_s4a_direction_immutability_mock_v1.py \
  dashboard/research_charts/tests/test_hlm_short_primary_s4b_hedge_lifecycle_mock_v1.py \
  dashboard/research_charts/tests/test_hlm_short_primary_s4b_automatic_rehedge_direction_parity_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1a_initial_tp_foundation_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1b_initial_tp_exchange_authority_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1b_step1_initial_primary_tp_order_prep_v1.py \
  tests/hlm_v2/test_strategy_direction_parity.py \
  tests/hlm_v2/test_direction_foundation.py \
  dashboard/research_charts/tests/test_hlm_real_initial_long_tp_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_tg22_chart_authority_restoration_v1.py \
  dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py \
  -q
# 151 passed @ candidate HEAD

# Agent 4 Step 1 cited 195 tests — independent QA to confirm exact node list vs R14; lineage bundle above is green.
```

## Exclusions honored

No coordinator, REAL start, production, LONG worktree writes, TG59/TG60 uptake, new persistence subsystems, assertion edits on ported tests.