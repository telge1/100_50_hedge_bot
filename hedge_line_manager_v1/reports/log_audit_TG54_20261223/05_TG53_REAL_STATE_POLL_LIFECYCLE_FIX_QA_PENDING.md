# HLM_V2_TG53_REAL_STATE_POLL_LIFECYCLE_FIX_QA_PENDING

- **Mode:** CONTROLLED / **DEV_ONLY** / **APPROVED_MINIMAL_CORRECTION** (Plan A only)
- **Protocols:** Global **V1.0.2** · HLM Master **V5**
- **Worktree (isolated LONG):** `/home/telgenbuescher/projects/hlm-v2-tg53-real-state-poll-lifecycle-wt-20261223`
- **Branch:** `dev/hlm-v2-tg53-real-state-poll-lifecycle-20261223`
- **Base commit:** `6620ce0ae0d342f992a0f5609891be7a9a4d625b` (R11 diagnostics)
- **Recovery comparison baseline:** `23353e0e261bc898e3e58c7ed526f4b3d453960f` (TG52 full runtime)
- **Plan:** [04_TG53_FINAL_PLAN_SAFETY_CORRECTION.md](../../../spread_recovery_hedge_short_dev/hedge_line_manager_v1/reports/log_audit_TG54_20261223/04_TG53_FINAL_PLAN_SAFETY_CORRECTION.md) — **Plan A only**
- **Production root:** **unchanged** (no deploy, restart, commit, or exchange writes)
- **SHORT worktree:** **untouched**

---

## Coordination status (pre-implementation, §8.2 draft — independent doc QA pending)

| Item | Recorded state |
|------|----------------|
| LONG diagnostics **R11** `6620ce0a` | DEV_VERIFIED; 3-file trace deploy manifest; **not** asserted on `:3000` served bytes for this assignment |
| TG53 live test / RCA | Complete (log audit + engine plan); **browser amend RCA open** (separate scope) |
| SHORT P1B Step 1 | DEV_VERIFIED / coordination verified; Step 2+ **not released** |
| This assignment | **LONG-only** frontend poll lifecycle (1 runtime JS file); new worktree @ `6620ce0a` |
| `HLM_PARALLEL_DEVELOPMENT_STATUS.md` | **Not updated in-repo** — single-writer §8.2 requires Agent 2 doc QA before commit to `development-standards` |

**Deviation note:** Production Git path `spread_recovery_hedge_short_dev` remains on chart-performance branch (R3); this fix is intentionally **off** production root per operator isolation rule.

---

## Changed files

| Path | Role |
|------|------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | **Approved** runtime change (Plan A) |
| `dashboard/tests/test_hlm_tg53_real_state_poll_lifecycle_v1.js` | Verification (VM + manual fake timers) — **not** production runtime |
| `dashboard/research_charts/tests/test_hlm_p5a_ensure_real_poll_cadence_v1.py` | Static asserts for idempotent poll wiring |

---

## Implementation summary (minimal diff)

1. **`_realPollSymbol`** — tracks armed symbol for idempotent `ensureRealPoll`.
2. **`ensureRealPoll`** — idempotent: reuse 1s timer + `_realPollTick` when symbol unchanged; extend **active** guard with existing `__HLM_ENTRY_COORDINATION_ACTIVE`; clear timers on terminal; backfill 20s full-state timer when REAL becomes true without resetting light poll; symbol change recreates timers once.
3. **START click** — `ensureRealPoll(sym)` immediately after `__HLM_ENTRY_COORDINATION_ACTIVE = true` (before `await` START).
4. **`applyRealSessionClientFlags`** — trailing `ensureRealPoll(focusSymbol())` so SSE/poll bodies self-heal arming without relying on START promise resolution.

**Unchanged:** poll intervals (1s / %40 full / %15 pending bind / 20s), `worker_tick: false`, amend handlers, overlay creation, worker/backend paths.

---

## Test evidence

| Command | Result |
|---------|--------|
| `node dashboard/tests/test_hlm_tg53_real_state_poll_lifecycle_v1.js` | **PASS** |
| `pytest dashboard/research_charts/tests/test_hlm_p5a_ensure_real_poll_cadence_v1.py` | **6 passed**, 1 failed (baseline `@6620ce0a`, not introduced by this diff) |
| `node dashboard/tests/test_hlm_chart_p4_confirmed_state_refresh_v1.js` | **OK** |
| `node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js` | **OK** |
| `node dashboard/tests/test_hlm_direct_state_push_canonical_overlay_id_v1.js` | **OK** |

**Pre-existing failure (6620ce0a baseline):** `test_refresh_coalescing_unchanged` expects literal `if (_realStateInFlight) return _realStateInFlight;` — file uses braced `if (_realStateInFlight) { return _realStateInFlight; }` (@4437). **Not** modified by this assignment.

**New static case:** `test_tg53_idempotent_poll_symbol_and_coordination` — **PASS**.

---

## Lifecycle behavior (mapped to acceptance list)

| # | Expectation | Evidence |
|---|-------------|----------|
| 1 | Regulärer START unchanged | Success path still calls `ensureRealPoll` after response; extra pre-`await` arming only |
| 2–3 | Pending START + idle poll must not kill arming | Coordination flag in `pollActive`; VM test arms on coordination before REAL |
| 4–5 | REAL confirmed via poll without SSE | `applyRealSessionClientFlags` → `ensureRealPoll` at end of every state body |
| 6 | Repeated updates preserve timer/tick | VM `test_idempotent_same_symbol_preserves_tick` |
| 7 | Pending-entry bind cadence | `% 15` logic untouched; pending still in `pollActive` |
| 8 | Full-state 20s cadence | Backfill path when REAL turns on without light-timer reset |
| 9 | Terminal / symbol change | VM terminal + symbol-change tests |
| 10 | No duplicate START | No new START calls added |

---

## Known limits

- **Stale light state during START:** If an early `live/real/state` body clears `entry_coordination_active` **before** the server reflects submit/REAL (no inflight in session payload), `applyRealSessionClientFlags` can still drop coordination and `ensureRealPoll` will stop — same class as today unless backend coordination reflects in-flight session. No new client flags added per plan.
- **Frozen tab / lost START promise:** Poll arming from click + state bodies addresses the **code gap** from TG53 RCA; cannot recover a fully frozen browser.
- **Plan B (startup authority):** **Out of scope** — separate assignment.

---

## Marker

`HLM_V2_TG53_REAL_STATE_POLL_LIFECYCLE_FIX_QA_PENDING`

**STOP** — await independent QA; no commit/deploy from implementer.