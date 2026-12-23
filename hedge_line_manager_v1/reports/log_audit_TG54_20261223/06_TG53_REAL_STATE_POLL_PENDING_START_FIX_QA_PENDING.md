# HLM_V2_TG53_REAL_STATE_POLL_PENDING_START_FIX_QA_PENDING

- **Mode:** CONTROLLED / **DEV_ONLY** / **APPROVED_MINIMAL_CORRECTION**
- **Protocols:** Global **V1.0.2** · HLM Master **V5**
- **Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg53-real-state-poll-lifecycle-wt-20261223`
- **Base:** `6620ce0a` + Plan A checkpoint `05_TG53_REAL_STATE_POLL_LIFECYCLE_FIX_QA_PENDING.md`
- **Runtime file (only production logic change):** `dashboard/static/js/research/hlm_hedge_manager_v1.js`
- **Production / SHORT / deploy / commit:** **none**

---

## Coordination (§8.2)

`HLM_PARALLEL_DEVELOPMENT_STATUS.md` remains **unchanged on `development-standards`** — prior open item (LONG poll lifecycle QA + Agent 2 single-writer doc pass) still applies. This correction does **not** assert production deploy or coordination file commit by implementer.

---

## Closed known limit

**Before:** Stale inactive `live/real/state` during pending START could clear `__HLM_ENTRY_COORDINATION_ACTIVE` and stop `ensureRealPoll`.

**After:** Symbol-bound `_realStartRequestInFlight` (HTTP START only, not REAL authority) keeps read-only polling active until:

- definitive START HTTP response (success or rejection) clears in-flight;
- poll applies server-confirmed `real_session_active` / `pending_entry_session_active` (clears in-flight);
- safe reset clears in-flight for symbol;
- transport error **does not** clear in-flight (exchange outcome unknown; poll continues, **no** START retry).

Stale poll during pending START: coordination flag preserved locally while in-flight (no REAL flags faked). `shouldApplyIncomingRealState(..., { source: "start_response" })` on START body prevents late START overwriting newer poll state.

---

## Code changes (summary)

| Mechanism | Purpose |
|-----------|---------|
| `armRealStartRequestInFlight` / `clear` / `isRealStartRequestInFlight` | Local START HTTP lifecycle per symbol |
| `ensureRealPoll` `pollActive` | Includes `isRealStartRequestInFlight(s)` |
| START dispatch | `armRealStartRequestInFlight(sym, startCorr)` before `await` |
| START HTTP completion | `clearRealStartRequestInFlight` on response; guarded `applyRealSessionClientFlags` on success |
| START rejection | Clear coordination + `ensureRealPoll` |
| `applyRealSessionClientFlags` | Preserve coordination while in-flight + stale inactive body |
| `applyRealStateBody` | Clear in-flight when poll confirms REAL/pending |
| Safe reset | `clearRealStartRequestInFlight(symUReset)` |

---

## Regression tests

| Test | Result |
|------|--------|
| `node dashboard/tests/test_hlm_tg53_real_state_poll_lifecycle_v1.js` | **PASS** — pending START + stale poll (a–h), rejection, transport, symbol mismatch, stale START response guard |
| `pytest …/test_hlm_p5a_ensure_real_poll_cadence_v1.py::test_tg53_idempotent_poll_symbol_and_coordination` | **PASS** |

Scenarios covered in node suite:

1. START dispatch, HTTP open, stale inactive poll → **poll stays armed**, timer/tick preserved  
2. Poll tick runs (`worker_tick: false` path via mock light refresh)  
3. REAL confirmed via poll, no SSE → worker timer backfill, cadence preserved  
4. Definite START rejection → polling stops  
5. Transport error (in-flight not cleared) → polling continues  
6. Symbol mismatch → no foreign poll  
7. Terminal REAL off → polling stops  
8. `shouldApplyIncomingRealState` blocks stale START response vs newer revision  

---

## Marker

`HLM_V2_TG53_REAL_STATE_POLL_PENDING_START_FIX_QA_PENDING`

**STOP** — independent QA; no commit/deploy.