# SHORT_P1A_INITIAL_TP_FOUNDATION — Agent 1 evidence (QA_PENDING)

**Protocol:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev`  
**Branch:** `feature/hlm-v2-short-primary-dev`  
**Baseline:** `7cbd0f5e` · functional reference `a0cd0845`  
**Pre-change tag:** `recovery-pre-short-p1a-initial-tp-foundation-7cbd0f5e-20261222T0930Z` (remote verified)

## Summary

- Canonical `DirectionProfile` initial-TP binding (LONG/SHORT) in `src/hlm/core/direction/profile.py`.
- Dashboard consumes mapping via `hlm_direction_config_v1.canonical_direction_profile` / `initial_tp_mapping_*` (no third definition).
- `initial_short_tp` hedge action + profile-parametrized chart resolve / preview apply.
- SHORT exit-state: `initial_short_tp_price`, `short_tp_price`, persist/clear/reset/realign (LONG wrappers unchanged).
- No exchange authority / amend / executor / coordinator changes.

## Regression (dev harness)

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev
export PYTHONPATH="src:$PWD/dashboard:$PWD" HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 \
  HLM_LIVE_PREVIEW_ENABLED=1 POOLS_OB_DELTA_BOT_ROOT="$PWD/pools+ob+delta_bot"
python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_short_p1a_initial_tp_foundation_v1.py \
  dashboard/research_charts/tests/test_hlm_short_primary_s*.py \
  tests/hlm_v2/test_strategy_direction_parity.py \
  dashboard/research_charts/tests/test_hlm_real_initial_long_tp_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_tg22_chart_authority_restoration_v1.py \
  dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py \
  -q
# 91 passed (representative bundle; SHORT P0 55/55 included)
```

## Exclusions honored

No merge to `hlm-v2`, no deploy, no exchange writes, no LONG production changes, no LONG price-authority port.

## Agent handoff

Independent SHORT analysis agent: review scope diff + evidence; confirm LONG paths unchanged and SHORT mock chart → preview → exit-state chain.