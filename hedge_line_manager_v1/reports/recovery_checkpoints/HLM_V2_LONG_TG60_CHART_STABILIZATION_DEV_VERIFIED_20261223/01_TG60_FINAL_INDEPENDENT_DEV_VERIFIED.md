# TG60 — final independent DEV verification

**Verdict:** `TG60_INDEPENDENT_DEV_VERIFIED`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED  
**Baseline:** `0ed4835a49d01eef5cdb2dcc504634f688ae4b92` (TG59)  
**SHORT:** untouched

## Runtime correction (+6 / −2 lines, 1 file)

| File | SHA256 |
|------|--------|
| `hlm_hedge_manager_v1.js` | `23744822f306a322a20077e25734bd1a40dfcdb097d2be2ed24a0b5c6c188bb1` |

Pre-TG60 production (:3000): `5e30435563884d05e82ab33a6487ebdb42f91c8639d337922a26d815d8d2da97`.

Unified poll/SSE `shouldApplyIncomingRealState`; poll `noteHlmStatePushApplied`; merge-noting preserves SSE `seq`.

## Regression tests — all PASS

`test_hlm_tg60_push_poll_revision_guard_v1.js` + TG50 overlay suites (fetch generation, direct push canonical ID, entry projection, P1–P4, preview drag stale rebase) + `node --check` — see independent verification doc.

## Non-blocking: flat-session revision metadata

When poll responses lack `session.state_revision` / `session.trade_generation`, the poll-path note may write `null` fields into the merged apply record (Object.assign overwrite). **Pre-existing / baseline-equivalent** exposure: monotonic memory is weakened only for bodies without session revision metadata. Practical impact negligible on current REAL paths (persisted session bodies carry revisions; `_realStateInFlight` serializes poll responses). Optional future hardening (out of TG60 scope): omit null keys in the poll note. Dashboard process restart still resets SSE `seq` bookkeeping — unchanged from baseline.

## Production compatibility (read-only) — erratum

Initial text here incorrectly claimed :3000 JS remained pre-TG60 (`5e304355…`). **Superseded** by `HLM_V2_TG60_PRODUCTION_RUNTIME_ACCEPTANCE_20261223/PRODUCTION_RUNTIME_RECONCILIATION.md`: at acceptance verification, disk and HTTP already served **`23744822…`** (= `4b670573` archive); eight-file `tg60_production_stack_compatibility.sha256` **8/8** on production disk. That state arose from an **unauthorized in-place edit** on the production tree during DEV (not a documented TG60 deploy).

## Pending

Operator personal browser / REAL trace acceptance **PENDING**. Formal TG60 `PRODUCTION_DEPLOY_DISARMED` lineage **not** claimed.