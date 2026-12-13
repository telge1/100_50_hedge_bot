# REAL arming — BLOCKED (2026-12-13)

**Requested status:** `HLM_FINAL_REAL_ARMED_READY_FOR_PERSONAL_OPERATOR_TEST`

**Outcome:** **Not issued.** Production **remains DISARMED.**

## Mandatory blocker (Close Rest signed % semantics)

| Check | Result |
|-------|--------|
| Operator `+0.9` preserved through persisted strategy | **FAIL** |
| Production preview `DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json` | `"close_rest_offset_pct": "0.9"` only |
| Effective read via `parse_close_rest_offset_from_strategy` | **-0.9** (`legacy_migrated: true`) |
| Trigger @ hedge 0.04806 | **0.04763** (expected **0.04849**) |

Evidence: `../HLM_TRADING_BOX_2X2_UI_PERSONALLY_VERIFIED_20261213/evidence/real_arm_semantics_blocker.json`

**Root cause (read-only analysis):** `apply_prepare_strategy_to_preview` stores positive `%` but does not persist `close_rest_offset_pct_semantics: signed_v2`. Missing semantics defaults to legacy unsigned migration, which inverts bare positive values.

**Agent action:** No application code changes per operator constraint. No `dashboard.service` restart. No DISARM override removal. **No exchange writes.**

## Gates that passed (pre-arm, DISARMED runtime)

| Gate | Status |
|------|--------|
| Production cumulative lineage hashes (25 paths) | PASS |
| Pool JS protected hashes | PASS |
| Bybit REST flat (long 0, short 0, orders 0) | PASS |
| `build_real_preflight` | PASS |
| Private WS overall READY | PASS |
| Worker heartbeat / subscriptions | PASS |
| Ledger long/short 0 | PASS |
| `real_session_active` false | PASS |
| `pending_entry_session_active` false | PASS |
| Canonical execution preflight | PASS |
| PLMA bundled pytest failures (4) | Harness/fixture isolation — not execution defects |

## Effective flags (unchanged)

Controlled deploy DISARM drop-in active: `zz-hlm-unified-controlled-deploy-disarm.conf`

`HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`, hedge/close-rest/re-hedge execution env overridden OFF.

**MainPID:** 1164514 | **Health :3000:** 200

## Operator next step (manual)

After a minimal code fix stamps `signed_v2` on prepare/START (or one-time semantics patch on persisted preview), re-run REAL safety gates and explicit arming procedure.