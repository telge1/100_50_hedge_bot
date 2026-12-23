# SHORT P1B Step 1.5 — scope correction (§5.7)

**Assignment:** `SHORT_P1B_STEP_1_5_SCOPE_CORRECTION_IMPLEMENTATION`  
**Status:** `SHORT_P1B_STEP_1_5_SCOPE_CORRECTED_QA_PENDING` — **Agent 4 verification required**  
**Coordination:** `development-standards` @ `a30c446` — `SHORT_P1B_STEP_1_5_SCOPE_CORRECTION_VERIFIED`  
**Parent (R16):** `f5d3da13a950c1f0b9a68ecb94a5ba5ee7f9c407`  
**Lifecycle baseline (R14):** `1afcf152d05a3fe947bc48d9e46c39259ed71a3a`  
**Pre-correction tag:** `recovery-pre-hlm-v2-short-p1b-step1-5-scope-correction-f5d3da13-20261223T2110Z`

## Scope (§5.7)

| Path | Change |
|------|--------|
| `hlm_live_real_exit_lifecycle_v1.py` | Revert TG55 `bind_manual_override_meta` block → byte-identical **R14** `1afcf152` |
| `test_hlm_tg56_minimal_correction_v1.py` | Test prep: exchange-confirmed `exit_legs` before persist (1 node) |
| `test_hlm_tg57_minimal_correction_v1.py` | Test prep (3 nodes + shared helper) |
| `test_hlm_tg57_simplified_price_authority_v1.py` | Test prep (race node + long_tp fixture before WS persist) |

**§5.6 trio** (`hlm_live_real_exit_leg_v1.py`, `hlm_live_real_session_v1.py`, `hlm_live_real_worker_bridge_v1.py`): unchanged vs **R16** `f5d3da13` (SHA256 verified before commit).

## File hashes (pre-commit)

```
hlm_live_real_exit_leg_v1.py      f341f531ef9834e8134ef96c5bef2d91f3becf3f  (= f5d3da13)
hlm_live_real_session_v1.py       bf21b24ea63fddaf96187f1c7421b85fab842814  (= f5d3da13)
hlm_live_real_worker_bridge_v1.py a260919070d5eb6210f14fb798335fb9ae3d2992  (= f5d3da13)
hlm_live_real_exit_lifecycle_v1.py c92dde3bcd821d94c54db77376b3ecb2118813bd  (= 1afcf152)
```

## Verification (Agent 3 — not DEV_VERIFIED)

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="src:$PWD/dashboard:$PWD" \
  HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_LIVE_PREVIEW_ENABLED=1 \
  POOLS_OB_DELTA_BOT_ROOT="$PWD/pools+ob+delta_bot"
python3 -m pytest -p no:cacheprovider -q  # 19 §5.6 persistence nodes → 19 passed
python3 -m pytest -p no:cacheprovider -q  # SHORT lineage bundle (21 files) → 223 passed, 2 failed
```

**19/19** §5.6 persistence nodes: PASS @ correction candidate.

**Lineage regression bundle:** **223 passed**, **2 failed** — both in `test_hlm_real_be_exit_overlay_integration_v1.py` (`test_tg9_sync_persists_both_confirmed_legs`, `test_independent_native_exit_drag_paths`). Same **2** failures reproduced on clean **R16** `f5d3da13` (pre-existing; not introduced by §5.7). Collected **225** nodes (lineage grew vs Agent 4 Step 1 **195** cite).

## Exclusions honored

No §5.6 trio edits, no TG55 production uptake, no assertion changes, no new modules/guards, no LONG/production/REAL-start changes.