# HLM V1 — Cooperative Yield unified compatibility (2026-12-12)

**Functional parent:** `f1be531c` (native amend overlay rebound guard)  
**Prior doc HEAD:** `1d2533a5`  
**Production:** MainPID `779586`, `HLM_COOPERATIVE_YIELD_ENABLED=0` (unchanged; no restart)

## Verdict

**READY_FOR_CONTROLLED_ACTIVATION** — existing `hlm_setup_cooperative_yield_v1.py` + worker `bind_periodic_yield` / `_reconcile_yield_boundary` remain compatible with the unified candidate after one narrow operator-path correction (duplicate nested `serialized_setup` removed from Initial LONG TP operator amend).

## Compatibility findings

| Area | Participates in cooperative yield | Notes |
|------|-----------------------------------|-------|
| Event-driven private WS ingestion | Indirect | `ws_ingest_only` uses non-blocking setup acquire; defers as `setup_lock_busy` rather than long block. Yield binding applies to **background periodic** reconcile only. |
| `ws_ingest_only` tick | No yield hold | Ingest path exits early inside lock; does not walk periodic yield boundaries. |
| Independent Position / Order Authority | Compatible | Post-yield session reload via `note_periodic_yield_boundary`; generation/setup checks unchanged. |
| Generation-safe execution ownership | Compatible | Personal amend registers before lock; yield targets oldest pending `request_id`. |
| Accounting recovery | Compatible | Not altered; yield abort paths preserve pending-intent semantics (P4B). |
| Initial LONG TP direct operator amend | **Yes** — `personal_amend_lock(..., kind="initial_long_tp_operator")` | Nested blocking `serialized_setup` removed so lock ownership is solely via amend handoff. |
| Partial / Hedge / Re-Hedge / Close Rest native amend | Yes | `personal_amend_lock` with registered kinds (P2/J). |
| Entry limit amend | Yes | `hlm_live_real_session_v1.py` |
| Overlay amendment authority guard | Orthogonal | Client-side `mergeHlmNativeAmendOverlayAuthority`; server yield unchanged. |

### Setup lock / `setup_lock_busy`

- **Periodic (blocking):** holds lock with `lock_hold`; may release once at `note_periodic_yield_boundary` when `cooperative_yield_enabled()` and no `protected_exchange_section` / `write_inflight`.
- **Personal amend:** `register_personal_amend` → `serialized_setup(..., amend_request_id=…)` → `acquire_personal_amend_lock` (condition-variable wait; not RLock queue).
- **Non-amend blocking callers:** `serialized_setup(blocking=True)` without `amend_request_id` waits on RLock until periodic completes (yield OFF → multi-second waits in P2 B).
- **Non-amend non-blocking:** ingest / some paths get `setup_lock_busy` and defer (`record_reconcile_deferred`).

### Safe boundaries (verified in P2 / P4B / unified C–E)

- Yield only at explicit boundaries; suppressed during `protected_exchange_section` (scenario C inflight).
- Does not interrupt in-flight periodic exchange mutation while `write_inflight > 0`.
- Single yield per tick; reacquire + session reload before continuing (scenarios E, F, I, unified C–E).
- Manual override / confirmed operator price respected on worker resume (scenarios F, E).
- Does not claim to preempt synchronous HTTP/REST inside operator or periodic threads.

## Narrow correction

**File:** `hlm_live_initial_long_tp_operator_amend_v1.py`  
Remove redundant inner `serialized_setup(sym, sid, blocking=True)` so operator amend uses only `personal_amend_lock` → `amend_request_id` handoff (aligned with hedge/partial native modules).

## Focused verification (mock / fake transport)

| Scenario | Result |
|----------|--------|
| A — amend holds lock, worker defers | P2 pass |
| B — 4s / 11s periodic holds, yield ON vs OFF | P2 pass; see lock-wait table below |
| C — Initial LONG TP operator during worker | `test_scenario_c_initial_long_tp_operator_yield_during_worker` pass |
| D — Partial TP native during worker | `test_scenario_d_partial_tp_native_yield_during_worker` pass |
| E — Worker resume respects operator TP | `test_scenario_e_worker_respects_operator_long_tp_override` pass |
| P4B targeted safety | 38 tests in p2+p4b+compatibility run pass |
| tg20 Initial LONG TP operator | 8 tests pass (with full p2+t g20 run in prior delivery) |

### Comparative setup-lock wait (P2 scenario B, monotonic fixture)

| Config | Phase1+Phase2 | `request_to_lock_ms` (amend) | `yield.wait_ms` |
|--------|----------------|------------------------------|-----------------|
| Yield ON (4s total) | 1.5s + 2.5s | ~1505 ms (median) | ~40 ms |
| Yield OFF (4s total) | 1.5s + 2.5s | ~4006 ms | — |
| Yield ON (11s total) | 4s + 7s | ~4005 ms | ~40 ms |
| Yield OFF (11s total) | 4s + 7s | ~11006 ms | — |

Production periodic holds of 5–11s wall time are expected to show similar **order-of-magnitude** reduction for registered personal amends when yield is enabled; fixture sleeps are not production HTTP latency.

## Remaining limitations

- Cooperative yield does **not** shorten operator wait while periodic thread is inside a **blocking synchronous REST** call (only between boundaries).
- `HLM_COOPERATIVE_YIELD_ENABLED=0` in production preserves legacy “wait for full periodic hold” behavior.
- WS ingest deferral remains `setup_lock_busy`; separate from yield gap telemetry.
- Unresolved blocking REST inside periodic reconcile still caps how early yield can occur (by design).

## Rollback

Revert functional commit; redeploy prior unified candidate `f1be531c` / doc `1d2533a5`. Re-arm yield only after operator-controlled env change (not part of this checkpoint).