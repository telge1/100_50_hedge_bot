# TG44 pending intent + recovery visibility — R2 QA pending

**Status:** `TG44_PENDING_INTENT_AND_RECOVERY_STATUS_FIX_R2_QA_PENDING`  
**Baseline:** `2446370a` · amend-fill-race tag `HLM_V2_TG44_AMEND_FILL_RACE_FIX_DEV_VERIFIED_20261222`  
**Operating mode:** CONTROLLED · DEV_ONLY · **not committed / not pushed**

## Corrections (R2 — D1 + D2 only)

### D1 — `dynamic_be_exit_sync_confirm_evidence_complete` (fail-closed)

Per dynamic BE leg (`long_tp`, `short_sl`), all required:

- `confirmed_at` > 0 and not before current intent `started_at` (existing ε=0.05 s)
- `requested_normalized_price` present (**no** `confirmed_price` fallback)
- Rounded price match vs `exchange_confirmed_price` (existing `round_trade_price`)
- Non-empty `applied_exit_revision`; both legs equal
- Existing generation / `exit_phase_owner` / `leg_is_exchange_confirmed` checks unchanged

**Writer verification:** `build_exit_leg_record` + `reconcile_trading_stop_price` on
`exchange_confirmed` path sets `requested_normalized_price`, `confirmed_at`,
`applied_exit_revision`, and `exchange_confirmed_price` (see
`test_build_exit_leg_record_exchange_confirmed_provides_gate_fields` with productive
reconcile hook). No synthetic field injection in the gate.

### D2 — `hlm_worker_setup_readiness_v1`

- Headline `hlm_execution_status` → `RECOVERY_PENDING` **only** when
  `accounting_recovery_pending`, `execution_accounting_pending`, or
  `accounting_recovery_remaining_deficits` present.
- `unresolved_pending_intent` remains in `readiness_conflicts` for visibility;
  normal in-flight intent alone → setup status `OK`.
- FAULT / `execution_fault` skip unchanged.

## Files touched (vs `2446370a`, uncommitted)

- `src/hlm/core/trading_manager/coordinator_pending_intent.py`
- `dashboard/research_charts/hlm_live_real_dynamic_be_authorization_v1.py`
- `dashboard/research_charts/hlm_live_real_exit_sync_v1.py`
- `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py`
- `dashboard/research_charts/hlm_worker_setup_readiness_v1.py`
- `dashboard/research_charts/tests/test_hlm_tg44_dynamic_be_pending_intent_finalize_v1.py`

## Regression (2026-12-22)

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_tg44_dynamic_be_pending_intent_finalize_v1.py \
  research_charts/tests/test_hlm_tg44_amend_fill_race_v1.py \
  research_charts/tests/test_hlm_composite_execution_identity_v1.py \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  research_charts/tests/test_hlm_partial_tp_native_amend_v1.py \
  -q
```

**Result:** **84 passed** (prior 77-battery + R2 negative controls / D2 / writer / FAULT)

| Evidence class | Status |
|----------------|--------|
| Automated pytest (above) | **EXECUTED — PASS** |
| Independent operator QA | **PENDING** |
| Browser / REAL | **PENDING** (not in scope) |
| Commit / push / deploy | **NOT AUTHORIZED** |

Pool / orderbook / delta / market / chart paths: **no changes**.

**STOP** — await independent operator QA before commit/tag/push.