# HLM V2 — Nine-step LONG PRIMARY chain (dev verified)

**Status:** `HLM_V2_NINE_STEP_CHAIN_DEV_VERIFIED`  
**Branch:** `feature/hlm-v2-combined-worker-p3-integration-v1`  
**Base:** `dedf9550`

## Test-only changes

`test_hlm_final_e2e_functional_acceptance_v1.py`:

- `TERMINAL_PENDING_INTENT_STATUSES` from `hlm_central_state_snapshot_v1` (same as `test_real_dry_run_full_lifecycle.py`).
- Export `build_final_e2e_env` for `test_long_primary_complete_trading_chain_integration_v1`.
- Preflight stubs target `hlm_instrument_precision_v1` / `hlm_live_price_snapshot_v1` (P2/P3 price path).
- `_FinalE2EFakeOM` sets `last_get_outcome` for `/v5/position/list` on position reads (positions_read_bridge contract).

No productive code changes.

## Verification

```bash
export PYTHONPATH="src:$PWD/dashboard:$PWD"
export HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_PRIVATE_READ_ENABLED=1
for run in 1 2 3; do
  python3 -m pytest -q \
    tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py::test_long_primary_complete_trading_chain_integration_v1
done
```

**Result:** **3/3 PASS** (includes step 9 second REAL START, modular worker ON).

No production merge or deploy.