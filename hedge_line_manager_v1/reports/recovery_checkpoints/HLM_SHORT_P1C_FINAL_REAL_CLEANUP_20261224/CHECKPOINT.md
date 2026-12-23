# HLM SHORT P1C — final REAL opening-hedge cleanup (§5.12)

**Assignment:** `SHORT_P1C_FINAL_REAL_CLEANUP_IMPLEMENTATION`  
**Coordination:** §5.12 · `SHORT_P1C_FINAL_CORRECTION_COORDINATION_QA_PASS` @ `development-standards` `0c2d20be`  
**Parent:** R21 `e3f7c1a3`  
**Prior DEV_VERIFIED (superseded for SHORT track):** R19 `4973eb9a`  
**Functional candidate (DEV_VERIFIED):** `34d1e9b57e3f85760df7665f3b833f87a0e1bba1` (`34d1e9b5`)  
**Independent QA:** Agent 4 **`SHORT_P1C_FINAL_REAL_CLEANUP_INDEPENDENT_QA_PASS`**  
**Status:** **`SHORT_P1C_FINAL_DEV_VERIFIED`**

## Production scope (3)

| File | Change |
|------|--------|
| `hlm_exit_remainder_apply_v1.py` | REAL: `fetch_worker_open_orders`, preview load, `process_long_exit_order_cleanup_tick` with snapshot; defer `mark_setup_completed` until opening cancel terminal |
| `hlm_hedge_open_cancel_v1.py` | SHORT-primary unfilled-hedge path into existing auth + execute; `source_path` / `ws_confirmed_final` |
| `hlm_hedge_cancel_authorization_v1.py` | **B1** `short_primary_initial_tp_exit` branch (REST long zero, no long-entry anchor, confirmed `short_tp`) |

## Test scope (1)

- `test_hlm_short_p1c_initial_tp_setup_completion_dl007_v1.py` — Scenario B: REAL executor reconcile path; Scenario A + DL007 retained

## Verification (Agent 3)

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="src:$PWD/dashboard:$PWD" \
  HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_LIVE_PREVIEW_ENABLED=1 \
  POOLS_OB_DELTA_BOT_ROOT="$PWD/pools+ob+delta_bot"
python3 -m pytest -p no:cacheprovider -q \
  dashboard/research_charts/tests/test_hlm_short_p1c_initial_tp_setup_completion_dl007_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1c_initial_tp_operator_drag_amend_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1c_tg55_manual_override_mirror_v1.py
# 9 passed

python3 -m pytest -p no:cacheprovider -q \
  dashboard/research_charts/tests/test_hlm_short_p1b_step2_initial_primary_tp_coordinator_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1.py
# 9 passed

# §5.6 persistence (19 nodes) — included in mandatory bundle below

# Mandatory SHORT lineage bundle (21 modules + growth)
python3 -m pytest -p no:cacheprovider -q <21-file list in Step 1.5 checkpoint + Step 2 + P1C + TG56–58 + BE overlay>
# Agent 4 mandatory regression: 195/195 PASS; full lineage run: 226 passed, 2 failed (pre-existing BE overlay)
```

### Known non-mandatory failures (documented)

| Node | Module |
|------|--------|
| `test_tg9_sync_persists_both_confirmed_legs` | `test_hlm_real_be_exit_overlay_integration_v1.py` |
| `test_independent_native_exit_drag_paths` | `test_hlm_real_be_exit_overlay_integration_v1.py` |

Same two failures as R17/R19 lineage; not introduced by §5.12.

## Exclusions honored

No worker bridge, evidence store, coordinator blocklist, drawing-ref, or §5.11 frozen paths edited. No REAL-start / production / integration.