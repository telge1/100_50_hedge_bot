# SHORT P1B Step 2 — Initial primary TP REAL sync

**Assignment:** `SHORT_P1B_STEP_2_INITIAL_PRIMARY_TP_REAL_SYNC`  
**Status:** `SHORT_P1B_STEP_2_INITIAL_PRIMARY_TP_REAL_SYNC_QA_PENDING` — **Agent 4 verification required** (no DEV_VERIFIED self-sign)  
**Coordination:** `development-standards` @ `9c363d64` — `SHORT_P1B_STEP_2_COORDINATION_VERIFIED`  
**Parent (R17):** `4820bf9cd35cdc9ac3bf41d19c31764e63995256`  
**Pre-change tag:** `recovery-pre-hlm-v2-short-p1b-step2-initial-tp-real-sync-4820bf9c-20261223T2305Z`

## Production changes (§5.8)

| File | Summary |
|------|---------|
| `hlm_exit_phase_v1.py` | Initial-phase `exit_levels_payload_for_sync` maps SHORT strategy `initial_short_tp_price` → `short_tp_price` |
| `hlm_live_real_exit_lifecycle_v1.py` | `direction_profile_for_real`; profile-parametric initial plan/skip/revision; `plan_initial_primary_tp_exit_sync`; `short_tp` in `exit_targets_from_plan`; dynamic-BE skip ignores unset `short_tp` |
| `hlm_live_real_initial_tp_authorization_v1.py` | Profile-aware primary/hedge qty + initial TP price-ready |
| `hlm_live_real_exit_sync_v1.py` | Initial replan via `plan_initial_primary_tp_exit_sync`; `short_tp` leg loop + native bind |
| `hlm_live_real_worker_bridge_v1.py` | **Initial-TP block only:** profile primary/hedge qty gate |
| `hlm_live_preview_sync_v1.py` | Post-confirm preview/chart persist profile-parametric (`short_tp` / `initial_short_tp`) |
| `coordinator_direction.py` / `hlm_direction_config_v1.py` | Remove `INITIAL_LONG_TP_SYNC` from SHORT block set only |
| `coordinator_evaluate.py` | Profile-aware `_maybe_allow_initial_long_tp_sync`; call on `S3_SHORT_CONFIRMED` |

**Frozen vs R17 (byte match):** `hlm_live_real_exit_leg_v1.py`, `hlm_live_real_session_v1.py`.

## Reused shared functions

- `plan_initial_primary_tp_exit_sync` / `build_full_primary_tp_trading_stop` (Step 1, unchanged)
- `plan_real_initial_long_tp_sync`, `initial_long_tp_worker_writes_authorized`, `sync_dynamic_exits_to_real_exchange`
- `resolve_initial_short_tp_from_chart`, `DirectionProfile` (`hlm.core.direction.profile`)
- Coordinator action **`INITIAL_LONG_TP_SYNC`** (no new action id)

## Known limitation (frozen `exit_leg_v1`)

`short_tp` REST reconcile reads `stopLoss` on short rows, not `takeProfit`. Step 2 chain tests monkeypatch `reconcile_trading_stop_price` for `short_tp`. **REAL** exchange-confirm parity for SHORT initial TP on short position `takeProfit` requires a future scoped `exit_leg_v1` change or operator-approved workaround — not in §5.8.

## Tests

**New:** 5/5 PASS — `test_hlm_short_p1b_step2_initial_primary_tp_coordinator_v1.py`, `test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1.py`.

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="src:$PWD/dashboard:$PWD" \
  HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_LIVE_PREVIEW_ENABLED=1 \
  POOLS_OB_DELTA_BOT_ROOT="$PWD/pools+ob+delta_bot"
python3 -m pytest -p no:cacheprovider -q \
  dashboard/research_charts/tests/test_hlm_short_p1b_step2_initial_primary_tp_coordinator_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1.py
```

**Lineage bundle (SHORT P1A–P1B + TG56–58 + BE overlay):** **184 passed, 5 failed** @ candidate (same pre-existing failures as R17 for TG56/TG57 subset + 2 BE overlay; no new failure vs R17 BE overlay after `short_tp` skip fix).

## Exclusions honored

No setup completion, DL007, dynamic BE, operator amend, TG55 `bind_manual_override_meta` edits, frozen session/exit_leg, `hlm_exit_sync_v1.py` edits, REAL-start, production deploy, LONG worktree writes.