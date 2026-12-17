# HLM V2 TG5 trade retirement — DISARMED controlled deploy

**Status:** `HLM_V2_TG5_TRADE_RETIREMENT_REAL_ARMED_OPERATOR_TEST_PENDING`  
**Deploy evidence:** [DEPLOY_EVIDENCE.md](./DEPLOY_EVIDENCE.md) (2026-12-17T15:25Z UTC local)  
**REAL re-arm:** [REAL_ARM_ACTIVATION_EVIDENCE.md](./REAL_ARM_ACTIVATION_EVIDENCE.md) (2026-12-17T15:33Z UTC)

## Classification

DISARMED five-file byte-deploy. **GOLDEN six** chart baseline unchanged. No production restart, RESET, or REAL START performed during verification.

## Candidate

| Field | Value |
|-------|--------|
| Commit | `9c002488e0ccd50edad650355b6d0b83d6872dc7` |
| Branch | `recovery/hlm-v2-cr-rh-coord-correction-20261217` |
| Functional fix commit | `9c002488` (trade retirement A–C; prerequisite for TG5 recovery) |
| E2E verification commit | `7918cca57851cedc7279c989959fb58819f7336b` |

## Five-file scope

| Path | Role |
|------|------|
| `src/hlm/reconciliation/flat_position_lifecycle.py` | Authoritative flat + accounting-pending + canonical release |
| `dashboard/research_charts/hlm_flat_accounting_recovery_v1.py` | Accounting recovery finalize |
| `dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py` | Bridge / stale snapshot helpers |
| `dashboard/research_charts/hlm_live_real_clean_start_v1.py` | Stale flat-reconciled partial cleanup |
| `dashboard/research_charts/hlm_safe_reset_setup_v1.py` | Canonical retirement at SAFE RESET |

Manifests:

- Production **before:** `manifests/deploy_runtime_five_before.sha256`
- Candidate `9c002488`: `manifests/deploy_runtime_five_candidate_9c002488.sha256`

## Verification (network-isolated, mock transport at OM boundary only)

| Test | Result |
|------|--------|
| `test_hlm_tg5_trade_retirement_correction_v1.py` | 6 passed |
| `test_hlm_tg5_trade_retirement_e2e_lifecycle_v1.py` (full lifecycle + accounting-pending START block) | 2 passed |
| `tests/hlm_v2/test_safe_reset_setup_v2.py` | 6 passed |
| `test_clean_start_realigns_persisted_exit_state_after_dynamic_trade` vs pre-change `6c2dedea` | **Same failure** (`dynamic_exits_armed` True) — pre-existing baseline |

E2E lifecycle covers: exchange-flat reconcile → accounting recovery pending (stale ledger) → finalize → SAFE RESET → hedge-open chart assignment → second `execute_start` market entry with mocked POST.

## Production hygiene (operator, post-deploy)

1. Confirm exchange flat and **DISARMED** (`HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`).
2. Byte-install five files from candidate `9c002488`; verify with candidate manifest.
3. `systemctl --user restart dashboard.service` only after operator approval; health 200.
4. **SAFE RESET** (`confirm=true`) for `DOGEUSDT` / `hlm-dogeusdt-baee881d-live`; verify `confirmed_position_snapshot` absent.
5. Clean REAL START only with separate operator arming approval.

## Rollback

```bash
PROD=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev
CKPT=/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG5_TRADE_RETIREMENT_DEPLOY_20261217
for f in \
  dashboard/research_charts/hlm_flat_accounting_recovery_v1.py \
  dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py \
  dashboard/research_charts/hlm_live_real_clean_start_v1.py \
  dashboard/research_charts/hlm_safe_reset_setup_v1.py \
  src/hlm/reconciliation/flat_position_lifecycle.py; do
  git -C "$PROD" checkout 6c2dedea -- "$f"
done
sha256sum -c "$CKPT/manifests/deploy_runtime_five_before.sha256" --prefix "$PROD/"
systemctl --user restart dashboard.service
```

## Recovery tags

- Pre-E2E: `recovery-pre-hlm-v2-tg5-e2e-verification-20261217T1800Z` → parent of E2E commit
- Post-E2E verified: `recovery-hlm-v2-tg5-e2e-verification-dev-verified-20261217T1800Z` → E2E commit SHA