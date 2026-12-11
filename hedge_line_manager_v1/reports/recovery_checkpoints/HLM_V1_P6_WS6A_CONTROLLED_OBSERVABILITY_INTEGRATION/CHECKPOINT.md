# HLM V1 P6-WS-6A — Controlled observability integration

**Status:** isolated integration only — **no production deploy, restart, or REAL writes**.

## Identities (verified)

| Role | Ref |
|------|-----|
| Functional P6-WS-5B HEAD | `dd8ecc97` (`hlm-p6/latency-development-10c46061`) |
| Observability HEAD | `bbebbd4d` (`feature/hlm-p6-ws-observability-v1`) |
| Common ancestor | `aaf5786a` |
| Integration merge | `f1902cc5` (`feature/hlm-p6-ws6-integration-v1`, merge of `dd8ecc97` + `bbebbd4d`) |
| Post-merge docs-only | `cee50c14` (this file’s SHA/tag lines only; see below) |
| Overflow correction | `f2da0e76` |
| Diagnostic / trading-path perf | `fcbb46f2` |
| Final tested HEAD | documentation commit recording this update (parent `fcbb46f2`) |
| Final recovery tag | `recovery-hlm-p6-ws6a-missing-deliverables-20261211T1529Z` → final tested HEAD |
| Integration tag (merge) | `recovery-hlm-p6-ws6-obs-integration-20261211T1510Z` → `f1902cc5` |
| Integration worktree | `/home/telgenbuescher/git_worktrees/hlm-p6-ws6-integration-dev` |
| Pre-integration tag | `recovery-pre-hlm-p6-ws6-obs-integration-20261211T1504Z` → `dd8ecc97` |
| Pre-overflow tag | `recovery-pre-hlm-p6-ws6a-overflow-safety-20261211T1518Z` → `cee50c14` |
| Protected production | `05cb76dc` |
| Frozen LONG baseline | `0bc51292` |

Source branches `hlm-p6/latency-development-10c46061`, `feature/hlm-p6-ws-observability-v1`, and `feature/hlm-short-s2-v1` were not modified.

## Merge method

`git merge --no-ff --no-commit feature/hlm-p6-ws-observability-v1` onto `dd8ecc97`. Textual merge was clean. Semantic ports were applied on the uncommitted tree before completing the merge commit.

## Conflict-resolution matrix

See operator report. Overlap files were not resolved with ours/theirs.

## CASE C

Restart hydrate (`_load_fills` → `PersistedExecDedupe.mark`) and in-memory ledger-seen union (`_try_apply`) both suppress a second apply. Traces report `resolved=True` with the actual resolver; CLI `case_c_unresolved` counts only `resolved=False`.

## Two-phase retirement

`hlm_flat_accounting_recovery_v1.py` emits `flat_accounting_lifecycle` for pending, START block, recovery attempt, incomplete, and final retirement. `process_real_worker_tick` binds `worker_tick_id` before `maybe_finalize_flat_accounting_recovery_at_worker_tick`.

## Checkpoint integrity: `f1902cc5` vs `cee50c14`

`f1902cc5` is the integration merge (parents `dd8ecc97` + `bbebbd4d`). `cee50c14` is **docs-only**: this CHECKPOINT’s identity table and rollback bullets (`+5/−2`). No functional code.

Later functional commits on this branch: overflow `f2da0e76`, diagnostic/perf `fcbb46f2`.

## Trading queue overflow safety (`f2da0e76`)

| Queue | Semantics |
|-------|-----------|
| Inbound `MESSAGE_QUEUE` | Eviction records identity, increments `message_queue_overflow_generation`, sets `exchange_synced=False` + `message_queue_overflow_unresolved`, overall `NOT_READY`, blocks `assert_ready_for_primary_entry` / `private_ws_entry_gate`. One daemon pump `hlm-ws-overflow-resync` runs existing `fetch_positions` / `fetch_open_orders`, authority ingest, and `recover_owned_order_executions`. Stale `mark_exchange_sync_complete` ignored when generation mismatches. READY not restored while unresolved or if a newer overflow landed. No extra WS client; capacity unchanged. |
| `WAKE_QUEUE` | Scheduling only. Dropped wake does not invalidate exchange sync or change authorization. Periodic reconcile still runs. |
| Trace writer | `dropped_queue_full` degrades diagnostics only; does not change READY / primary-entry gate. |

## Trading-path logging performance (`fcbb46f2`)

Equivalent synthetic workload: 40 cycles of position + order + execution envelope enqueue/ingest, order-authority ingest, position-hint + REST reconcile, and ledger `apply_fill`. Not the OBS-C 400-event emit-only benchmark.

| Mode | elapsed_s | q_wait_avg_ms | q_wait_max_ms | lock_hold_ms | writer_HWM | enqueued | written | dropped_queue | writer_err | peak_RSS_KB |
|------|-----------|---------------|---------------|--------------|------------|----------|---------|---------------|------------|-------------|
| OFF | 0.0123 | 0.109 | 0.371 | 2.059 | 0 | 0 | 0 | 0 | 0 | 62700 |
| NORMAL | 0.0253 | 0.151 | 0.243 | 2.057 | 197 | 198 | 198 | 0 | 0 | 62956 |
| DEBUG | 0.0463 | 0.206 | 0.349 | 2.055 | 558 | 559 | 559 | 0 | 0 | 63468 |
| FULL | 0.0768 | 0.525 | 1.049 | 2.055 | 838 | 839 | 839 | 0 | 0 | 64108 |

`setup_lock` duration is emitted after `serialized_setup` release. `trace_emit` queues JSONL to the async writer; no new synchronous disk write was added inside the setup lock.

## Diagnostic coverage (`fcbb46f2`)

| Topic | Event | Identities |
|-------|-------|------------|
| Hedge setup mismatch on drawing | `drawing_setup_mismatch` (NORMAL) | drawing_id, drawing_setup_id, expected_setup_id, live_setup_id, trade_generation, preview_vs_real, rejection_reason |
| Initial TP | `initial_long_tp_decision` (NORMAL) | eligible, submitted, reason; submission uses actual_exchange_writes |
| S9 | `coordinator_evaluation` (DEBUG/FULL) | s9_state, s9_blockers[{action,reason}] |
| Native amend | `native_amend_price` (NORMAL) | requested_price, confirmed_price, price_confirmed |
| Browser refresh overlay | `overlay_restore` (NORMAL) | restore_source=`browser_session_refresh` |

## Tests

Merge baseline: **128 passed**. Missing-deliverables focused: overflow 6, diagnostic 5, trading-path perf 1. Regression: OBS-A/B/C, P6-WS-1..5, 5A, 5B, integration — **122 passed** on the `fcbb46f2` tree (includes the 12 new tests).

## Rollback

- Final missing-deliverables result: `recovery-hlm-p6-ws6a-missing-deliverables-20261211T1529Z`.
- Overflow-only: `f2da0e76`.
- Integration merge: `recovery-hlm-p6-ws6-obs-integration-20261211T1510Z` (`f1902cc5`).
- Pre-integration 5B: `recovery-pre-hlm-p6-ws6-obs-integration-20261211T1504Z` (`dd8ecc97`).
- Do not move production `05cb76dc` or personally verified `0bc51292`.
