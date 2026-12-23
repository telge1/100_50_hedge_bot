# HLM_V2_TG53_REAL_STATE_POLL_START_CORRELATION_FIX_QA_PENDING

- **Mode:** CONTROLLED / **DEV_ONLY** / **APPROVED_MINIMAL_CORRECTION**
- **Protocols:** Global **V1.0.2** · HLM Master **V5**
- **Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg53-real-state-poll-lifecycle-wt-20261223` (uncommitted)
- **Baseline:** `6620ce0a`
- **Prior QA:** [07_TG53_REAL_STATE_POLL_LIFECYCLE_FINAL_QA.md](../../../../spread_recovery_hedge_short_dev/hedge_line_manager_v1/reports/log_audit_TG54_20261223/07_TG53_REAL_STATE_POLL_LIFECYCLE_FINAL_QA.md) — race on delayed **rejection**
- **Runtime:** `dashboard/static/js/research/hlm_hedge_manager_v1.js` only (logic)
- **No** commit · deploy · restart · production · SHORT Step 2+

---

## QA blocker closed (correlation)

| Issue | Fix |
|--------|-----|
| Symbol-only `clearRealStartRequestInFlight(sym)` let stale rejection clear newer in-flight | `clearRealStartRequestInFlight(sym, correlationId)` — clears **only** when correlation matches |
| Delayed rejection reset REAL after poll confirmation | Early return when `!realStartResponseCorrelationMatches`; rejection cleanup only if `!sessionAlreadyLive` |
| Overlapping START dispatches | `isRealStartRequestInFlight(sym)` → `start_suppressed` (no second dispatch) |
| Poll/reset clears | `clearRealStartRequestInFlightForSymbol(sym)` (server-confirmed session / reset) |

`shouldApplyIncomingRealState(..., start_response)` unchanged for delayed **success** responses.

---

## Coordination (§8.2 — writer handoff)

Per **07** §2: authorized writer may update `HLM_PARALLEL_DEVELOPMENT_STATUS.md` with:

- LONG TG53 poll lifecycle trilogy (Plan A + pending START + correlation) **QA_PENDING** on this worktree
- **Do not** imply SHORT P1B Step 2+ release
- **Do not** claim production deploy of `6620ce0a` diagnostics manifest or this JS candidate

Implementer did **not** commit coordination file (single-writer / Agent 2 QA).

---

## Tests (re-run)

| Command | Result |
|---------|--------|
| `node dashboard/tests/test_hlm_tg53_real_state_poll_lifecycle_v1.js` | **PASS** (incl. delayed rejection after poll REAL, corr mismatch, overlap) |
| `pytest …/test_hlm_p5a_ensure_real_poll_cadence_v1.py::test_tg53_idempotent_poll_symbol_and_coordination` | **PASS** |
| P3/P4/direct-state-push node tests | **OK** (prior tranches) |

---

## Marker

`HLM_V2_TG53_REAL_STATE_POLL_START_CORRELATION_FIX_QA_PENDING`

**STOP** — await independent functional QA before HLM commit.