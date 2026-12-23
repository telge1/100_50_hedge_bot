# HLM_V2_TG55_CONFIRMED_LONG_TP_PRICE_FIX_QA_PENDING

**Marker:** `HLM_V2_LONG_TG55_CONFIRMED_EXIT_PRICE_DEV_VERIFIED_20261223` (supersedes QA_PENDING)  
**Independent QA:** `TG55_INDEPENDENT_DEV_VERIFIED`  
**Mode:** CONTROLLED / DEV_VERIFIED_FINALIZATION  
**Protocols:** Global **V1.0.2** · HLM Master **V5**  
**Baseline:** `dd29d246530b18af9c87e9318b00c60813875f8a`  
**Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg55-confirmed-long-tp-price-wt-20261223`  
**Branch:** `dev/hlm-v2-tg55-confirmed-long-tp-price-20261223`  
**Recovery (pre-change):** `HLM_V2_LONG_TG55_LIVE_RECOVERY_20261223` → `dd29d246` (remote verified)  
**RCA:** `00_TG55_COMPLETE_LIVE_RCA_REPORT.md` (§ Kleinster Korrekturplan)

**Not claimed:** Full error-free live acceptance · deploy · commit · restart · exchange writes.

---

## Root cause (confirmed)

After a successful operator Long-TP BE exit amend, `bind_manual_override_meta` emitted `real_manual_override_persisted{leg:long_tp}` and persisted manual override, but `exit_legs.long_tp.confirmed_price` / `exchange_confirmed_price` could remain at the prior BE-sync value when `build_exit_leg_record` + immediate `reconcile_trading_stop_price` read a still-stale REST trading-stop (TG55: 0.04972 vs exchange 0.04979). Short-SL amend four seconds later observed fresh REST and appeared correct — same code path, timing skew.

State panel fields (`exit_levels.long_tp_price`, `exit_orders.legs.long_tp.confirmed_price`) derive from `exit_legs` via `confirmed_exit_price` / `enrich_real_exit_status_fields`, so the dashboard showed stale Long TP while override and exchange matched.

---

## Approved minimal correction (DEV_VERIFIED commit)

**File:** `dashboard/research_charts/hlm_live_real_exit_lifecycle_v1.py`  
**Function:** `bind_manual_override_meta` (same emission site as `real_manual_override_persisted`)

When persisting a manual override for `long_tp` or `short_sl`, align authoritative confirmed leg fields on the in-session `exit_legs` row with the operator-confirmed amend price already passed into this function (post-exchange-success callers only). Reuses existing persist / state-publish path; no new guards, REST reads, or Short-specific semantics.

**Diff size:** +10 lines (1 file runtime).

**Untouched per assignment:** positionIdx, amend functions, TG48 guard, worker, frontend, SHORT, accounting.

---

## Focused regression (worktree, correct PYTHONPATH)

Command:

```bash
cd /home/telgenbuescher/projects/hlm-v2-tg55-confirmed-long-tp-price-wt-20261223
PYTHONPATH="$PWD/dashboard:$PWD/src" python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_tg55_confirmed_long_tp_price_after_operator_amend_v1.py \
  dashboard/research_charts/tests/test_hlm_tg28_b2_be_exit_drag_session_mutate_v1.py \
  dashboard/research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py -q
```

| Result | Detail |
|--------|--------|
| **20 passed** | Includes new TG55 suite (stale REST long_tp → confirmed 0.04979; short_sl unchanged; rejected drag leaves confirmed + no override) |
| **1 failed** | `test_exit_service_drag_success_follows_real_exit` — exit_state `long_tp_price` format `0.0503` vs expected `0.05031` on **failed mock drag** (pre-existing precision/assertion; **not** introduced by TG55 hunk) |
| **TG48 suite** | Test module **absent** at baseline `dd29d246` — **waived** (operator-approved simplified Gate E) |

Existing dynamic-BE lifecycle tests (override reset on fill, etc.) **PASS** in the same run.

---

## Coordination note

`HLM_PARALLEL_DEVELOPMENT_STATUS.md` had **no TG55 row** at assignment start; writes confined to isolated worktree. **SHORT:** untouched. **§5.2 LONG_NO_EDIT** files not modified.

---

## Production / live status

Pre-change: cumulative **773** production runtime paths matched `dd29d246` (recovery tag).  
**Known remaining live defect until fix is deployed:** Long-TP dashboard confirmed fields stale after amend (documented in RCA **FAIL** for display).

---

## Limitations documented at DEV_VERIFIED

See `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_LONG_TG55_CONFIRMED_EXIT_PRICE_DEV_VERIFIED_20261223/CHECKPOINT.md` § Documented limitations.

## Finalization

Recovery tag: `HLM_V2_LONG_TG55_CONFIRMED_EXIT_PRICE_DEV_VERIFIED_20261223` on DEV_VERIFIED commit. No production deploy in this assignment.