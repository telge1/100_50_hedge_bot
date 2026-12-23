# SHORT P1B Step 2 — REST confirmation correction (§5.9)

**Assignment:** `SHORT_P1B_STEP_2_REST_CONFIRMATION_CORRECTION`  
**Status:** `SHORT_P1B_STEP_2_REST_CONFIRMATION_CORRECTED_QA_PENDING` — **Agent 4 verification required**  
**Coordination:** `development-standards` @ `9cbbdde` — `SHORT_P1B_STEP_2_REST_CONFIRMATION_CORRECTION_INDEPENDENT_QA_PASS` (doc diff vs `ec55cbf`, SHA256 `07e66436…`)  
**Parent (R18):** `90b81eae0e3367157fa18b085573412187bb3e8b`  
**Pre-change tag:** `recovery-pre-hlm-v2-short-p1b-step2-rest-confirmation-correction-90b81eae-20261224T0010Z`

## Production change

| File | Change |
|------|--------|
| `hlm_live_real_exit_leg_v1.py` | **`trading_stop_from_position_rows` only:** `long_tp`/`short_tp` → respective rows + `takeProfit`; `short_sl`/`long_sl` → respective rows + `stopLoss` |

## Test change

| File | Change |
|------|--------|
| `test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1.py` | Removed `_short_tp_reconcile_patch`; REST mapping + reconcile unit cases; E2E + coordinator enforcement (`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`); preview persist from exchange-confirmed leg (no `confirmed_price` bypass) |

## Scope verification

All **nine** §5.8 production modules **byte-identical** to **R18** `90b81eae`.

## Verification (Agent 3 — not DEV_VERIFIED)

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="src:$PWD/dashboard:$PWD" \
  HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_LIVE_PREVIEW_ENABLED=1 \
  POOLS_OB_DELTA_BOT_ROOT="$PWD/pools+ob+delta_bot"
python3 -m pytest -p no:cacheprovider -q \
  dashboard/research_charts/tests/test_hlm_short_p1b_step2_initial_primary_tp_coordinator_v1.py \
  dashboard/research_charts/tests/test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1.py
# 9 passed
```

**Lineage bundle (SHORT P1A–P1B + TG56–58 + BE overlay):** **188 passed, 5 failed** — same **pre-existing** failures as **R18** (3 TG56/TG57 + 2 BE overlay); **no new** failures attributable to §5.9.

## Exclusions honored

No §5.8 module edits, no session/bridge/lifecycle changes, no TG55/setup-completion/dynamic-BE/operator-amend, no REAL-start/production.