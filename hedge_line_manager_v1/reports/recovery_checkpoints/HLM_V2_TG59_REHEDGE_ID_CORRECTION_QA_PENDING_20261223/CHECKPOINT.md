# HLM_V2_TG59 — Re-Hedge orderLinkId correction (QA_PENDING)

**Status:** `TG59_REHEDGE_ID_CORRECTION_QA_PENDING`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · DEV_ONLY  
**RCA:** `TG59_BE_OVERLAY_REGRESSION_ROOT_CAUSE_CONFIRMED` / `00_TG59_REHEDGE_AND_REFRESH_RCA.md`  
**Baseline:** `38f19a3d51ca007de276681383498c55a36e88a1` (TG58 functional)  
**Pre-change recovery tag:** `HLM_V2_LONG_TG59_REHEDGE_ID_PRECHANGE_RECOVERY_20261223` → `38f19a3d` (remote verified)  
**Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg59-minimal-rehedge-id-wt-20261223`  
**SHORT:** untouched

## Runtime change (2 files, minimal)

| File | Change |
|------|--------|
| `hlm_live_rehedge_prepare_v1.py` | Require `generation`; pass to `hedge_line_order_link_id` + idempotency key |
| `hlm_live_rehedge_execution_v1.py` | `resolve_order_link_generation(session_doc, re_hedge_50, ref)` → prepare |

No new retry/recovery/guards.

## Verification

| Gate | Result |
|------|--------|
| TG61/TG63 duplicate repro (`generation=1`) | **PASS** — identical `h:bb600d70:830a6c6c`, simulated 110072 on second create |
| Distinct trade generations | **PASS** — gen 61 vs 63 distinct links, both accepted |
| Multiple cycles same trade | **PASS** — `rehedge_cycle_gen` via `resolve_order_link_generation` |
| Deterministic reuse / restart | **PASS** — logical identity + `order_map.generation` |
| TG63 simulated flow (submit → persist → overlay) | **PASS** |
| `test_hlm_tg59_rehedge_order_link_id_v1.py` | **6/6 PASS** |
| TG55–TG58 mandatory batch | **30/30 PASS** |
| `test_hlm_dynamic_rehedge_v1.py` (subset) | **7/8 PASS** (1 baseline failure: `test_rehedge_fill_cancels_close_rest_plan`) |
| `test_hlm_real_test_03_v1.py` | **1/3 PASS** (2 baseline exchange-guard failures — env isolation, unchanged on baseline) |

## Active REAL trade TG63 — operator recovery (read-only)

Per RCA §A.4 step 4: TG63 session has terminal `REHEDGE_REJECTED` lifecycle after 110072; **deploying this fix alone does not clear REJECTED** for trade_generation **63**. **Separate operator recovery is required** before automatic Re-Hedge can submit on that session (reset/clean-start or explicit lifecycle handling — **not executed** in this assignment).

## Await

Independent QA before commit, tag, or production byte-deploy.