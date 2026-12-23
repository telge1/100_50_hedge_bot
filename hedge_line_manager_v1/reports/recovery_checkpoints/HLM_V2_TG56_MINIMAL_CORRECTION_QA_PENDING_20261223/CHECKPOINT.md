# HLM_V2_TG56_MINIMAL_CORRECTION_QA_PENDING

**Marker:** `TG56_MINIMAL_CORRECTION_QA_PENDING`  
**Protocols:** Global **V1.0.2** · HLM Master **V5** · **CONTROLLED** / **DEV_ONLY**  
**Functional baseline:** TG55 `0017c7c97747f3b0df4a70ddbec6fd379d1d9ed3`  
**Recovery authority:** `HLM_V2_LONG_TG55_CONFIRMED_EXIT_PRICE_DEV_VERIFIED_20261223`  
**Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg56-minimal-correction-wt-20261223`  
**Branch:** `dev/hlm-v2-tg56-minimal-correction-20261223`  
**RCA / plan:** TG56 live flicker RCA + minimal correction plan (TG57 sequence)

**Not committed** — await independent QA.

## Modified files

| File | Functions |
|------|-----------|
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | `_P1HFG_WORKER_OWNED_SESSION_KEYS`, `_snapshot_worker_owned_session_fields`, `_worker_owned_session_patch`; **Fix 1** at post-`process_p1hfg_tick` persist (~1385) |
| `dashboard/research_charts/hlm_live_real_exit_leg_v1.py` | `build_exit_leg_record` (elif-prev branch); `apply_sync_leg_result` (unchanged branch) |
| `dashboard/research_charts/tests/test_hlm_tg56_minimal_correction_v1.py` | TG57 A/B + TG55 regression + superseded-override safety |

## Fix 1 — field ownership (@ ~1385)

**Before:** `persist_real_session_patch(sym, live_setup_id, sess_doc)` (whole stale tick snapshot).  
**After:** snapshot worker-owned keys before `process_p1hfg_tick`, persist only `_worker_owned_session_patch(before, after)`.

**Patch keys (worker-owned):** `position_authority`, `hedge_lifecycle_p1hfg`, `hedge_close_25_fill_confirmed`, `hedge_close_25_fill_confirmed_generation`, `hlm_main_state`, `hlm_order_substates`, `hlm_state_snapshot_meta`, `pending_intent`, `confirmed_position_snapshot`, `opening_writes_blocked`, `order_map`, `partial_tp_fill_history`, `execution_accounting_pending`, `execution_accounting_recovery_recommended`, `exchange_lifecycle_confirmations`.

**Not written:** `manual_exit_overrides`, `manual_exit_override_meta`, operator `exit_legs` confirmed fields.

## Fix 1 — audit sites 474 / 861 / 1810

| Line | Action |
|------|--------|
| **474** | **Unchanged** — WS-ingest same-tick path; TG57 repro not attributed here |
| **861** | **Unchanged** — post-fill/applied-execution path; fill/override reset semantics preserved |
| **1810** | **Unchanged** — full-trade closure path; no independent TG57 stale interleave repro |

## Fix 2 — exit leg rebuild

- **`build_exit_leg_record`:** when reusing prev confirmed without fresh exchange success, if `manual_exit_overrides[leg] == requested_normalized_price`, keep override price as confirmed (no stale prev BE).
- **`apply_sync_leg_result` (unchanged):** do not replace prev confirmed with plan `want` when prev confirmed equals session override.

## Reproduction (isolated harness + pytest)

| Scenario | Baseline `0017c7c9` | Candidate |
|----------|---------------------|-----------|
| A — operator persist then stale worker persist | override lost, long_tp → BE | **PASS** — override + confirmed preserved |
| B — zero-write rebuild, overrides intact | short/long confirmed → BE | **PASS** — both **0.04973** |
| TG55 stale REST operator persist | PASS (regression test) | **PASS** |
| Superseded override ≠ requested | — | confirmed stays **BE** (no false promotion) |

## Regression (`PYTHONPATH=dashboard:src`)

| Suite | Result |
|-------|--------|
| `test_hlm_tg56_minimal_correction_v1.py` | **4/4 PASS** |
| `test_hlm_tg55_*` + TG28 B2 + dynamic BE + TG34 + TG44 | **45/46 PASS** |
| `test_hlm_tg28_c_final_integration_v1.py` | (see test run log) |
| `test_hlm_initial_tp_price_authority_fix_v1.py` | (see test run log) |
| Pre-existing | `test_exit_service_drag_success_follows_real_exit` **FAIL** (`0.0503` vs `0.05031`) — not introduced by TG56 |

## Remaining risks

1. Whole-document persist at **474/861/1810** unchanged; concurrent operator amend during those tick phases is theoretically possible but not TG57-proven.
2. Worker BE sync can still plan writes when disk state is corrupt; Fix 1 prevents the primary TG57 wipe.
3. Override equality guard does not treat unconfirmed requested prices as confirmed without matching override.

## SHORT / production

Untouched · no deploy · no restart · no exchange writes.