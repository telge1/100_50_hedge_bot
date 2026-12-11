# HLM V1 — Native Amend Latency P3: Safety and Latency Boundary Audit

Status: `HLM_V1_NATIVE_AMEND_LATENCY_P3_SAFETY_BOUNDARY_AUDIT_COMPLETE`

Engineering recommendation: **C. P2 contains a safety issue that must be corrected before proceeding.**

This phase did not change functional source, hedge or re-hedge strategy, Dynamic BE, TP/SL, Partial TP, pool runtime, polling, the Bybit interface, or production configuration. It did not deploy, restart production, or send a real exchange write. No additional yield checkpoint was implemented.

## Recommendation

P2's cooperative yield releases the setup lock at a real safe point and does not split an in-flight exchange write or the two Dynamic BE legs. An amend that is already waiting when the periodic worker acquires the lock yields at `before_pending_entry`, before the flat snapshot, the position read, and the worker tick. An amend that arrives later uses the next unused checkpoint. It does not, by itself, wait for the remainder of the tick.

The blocking defect is after that handoff. `process_real_worker_tick` builds `fresh_positions_fn` from the confirmed position snapshot and only then calls `_yield_tick("before_p1hfg")`. The yield reloads the session and replaces accounting. It does not rebuild `fresh_positions_fn`. `resolve_long_position_for_hedge_tick` prefers that captured probe and, when the probed long quantity is positive, returns `CONFIRMED_LONG_ACTIVE` without reading positions again.

A mock handoff made the persisted snapshot and the refreshed accounting flat (`long_qty` 0) while the probe still returned `100`. The hedge decision stayed `CONFIRMED_LONG_ACTIVE` for quantity 100. A position that closes or shrinks during the yield gap can therefore still authorize the next hedge decision. That has to be corrected before browser integration. The correction is to rebuild the position probe from the post-yield session and the post-yield position read. It is not another yield checkpoint.

The measured mock delays are not a reason to add checkpoints. On the scaled reconstruction, the largest extra wait before the first protective write was 30.73 ms, against a 125.86 ms worker that still ran the full phase order. That figure is a mock. It is not a production latency claim, and it is not the sub-2-second target.

## Protected checkpoints

| Ref | Peeled commit | Role |
| --- | --- | --- |
| `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` | `0bc512921e5fec1934159dabde467fc3e5766864` | Frozen functional baseline. Not moved. |
| `c4f9468a9ee3f08445ffd45ec8d75c41a75eba4e` | implementation commit | P2 cooperative yield |
| `2a5d4bea7902fef9c3d36275a156c717fd55faed` | P2 final HEAD and current branch HEAD | Matches `origin/hlm-real-chart-sync-long-exit-cleanup` |
| `recovery-pre-hlm-native-amend-latency-p3-audit-20261211T0834Z` | peels to `2a5d4bea7902fef9c3d36275a156c717fd55faed` | P2 recovery checkpoint taken before this audit. Annotated object `7c187cc2f8a2389c2e0108e68b4216675509ea27`, present on `origin`. |

The frozen tag object on `origin` is `27497c8efa193dea59ac7649e29aba915c29d548`. Local `git rev-parse HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210^{}` is `0bc512921e5fec1934159dabde467fc3e5766864`.

P2 status remains `HLM_V1_NATIVE_AMEND_LATENCY_P2_COOPERATIVE_YIELD_MOCK_VERIFIED`. This audit does not withdraw the P2 mock result. It adds a defect that blocks browser integration.

## Lock-held lifecycle

Periodic reconciliation holds the per-setup `RLock` from `serialized_setup` in `reconcile_owned_session` until the function returns, except for the single cooperative yield. Priority WS fills use a blocking acquire and never enter the periodic yield context. A read-only REST call is not treated as a yield point. The worker yields only when it reaches an explicit checkpoint and the current call has returned.

| Phase | Where | REST | Local mutation | Exchange write | Yield |
| --- | --- | --- | --- | --- | --- |
| Lock acquire, load session and preview | `hlm_autonomous_worker_v1.py` before line 351 | None | None yet | None | `before_pending_entry` is safe. Nothing has been authorized. Reload replaces the session and preview. |
| Pending-entry reconcile | lines 369–397, only when `pending_entry_session_active` | Pending-entry reads inside that function | May promote the session | Only if that function itself writes, and only before it returns | Next checkpoint is `after_pending_entry`. Do not yield inside the call. An active `ORDER_CONFIRMED` session skips this block, so the two checkpoints are adjacent. |
| Flat snapshot | lines 417–463 | `reconcile_flat_position_lifecycle_session` reads positions and open orders | May release ownership and persist | May cancel or release before it returns | `after_flat_reconcile` is safe after the call returns. Yielding during the call is not. |
| Position confirmation | lines 477–523 | `executor.reconcile_positions` | `update_position_authority_from_reconcile` persists authority before the next checkpoint | None in this block | `after_position_confirmation` refetches positions and copies `long_qty` from the probe. It does not call `update_position_authority_from_reconcile` again. |
| Pre-tick open orders | lines 551–553 | `fetch_worker_open_orders` | Snapshot passed into the tick | None | No checkpoint between this fetch and the tick. The next checkpoint is inside the tick. |
| Tick preamble | `hlm_live_real_worker_bridge_v1.py` through line 389 | `maybe_correct_phantom_worker_short` can call `reconcile_positions` again (`hlm_worker_engine_v1.py` line 913) when the ledger still shows a short | That helper can rewrite fills and accounting if it decides the short is phantom | None in the preamble | Not safe inside the phantom correction. `before_p1hfg` is after it. |
| Position probe capture | lines 366–387 | None | Closes `fresh_positions_fn` over the current confirmed snapshot | None | This happens **before** `_yield_tick("before_p1hfg")` at line 389. The closure is not rebuilt when the yield returns. |
| P1HFG hedge / partial TP | lines 392–499 | Uses the captured probe | Persists session after the call | Protected by `p1hfg_tick` until the call returns, including its confirmation | Next checkpoint is `before_deferred_activation` at line 550. A yield inside the section is refused. |
| Deferred activation | lines 553–558 | Inside the activation call | Inside the call | Protected by `deferred_activation` | `before_initial_tp` at line 560 is after it. Initial scope keeps this call disabled. |
| Initial long TP | lines 563–650 | Inside `sync_dynamic_exits_to_real_exchange` when the block runs | Persists legs after the call | The sync itself is not wrapped in `protected_exchange_section`. Nothing inside it calls a yield checkpoint, so the current code does not yield mid-write. | The checkpoint is only `before_initial_tp`. |
| Dynamic BE | lines 651–776 | Inside the one sync call | Persists legs after both legs return | `dynamic_be_legs` covers both legs, line 712 | A probe inside the section is suppressed. Next checkpoint is `before_full_trade_closure` at line 777. |
| Full-trade closure and initial-TP completion | lines 777 and 821 | Inside those calls when they run | Persist after the call | Not wrapped; checkpoints are before the calls | `before_initial_tp_completion` is the last checkpoint. |
| Readiness, audit, lock release | `hlm_autonomous_worker_v1.py` after the tick | None required | Audit append | None | No checkpoint. An amend here waits for the tail only. |

`_yield_tick` (`hlm_live_real_worker_bridge_v1.py` lines 255–296) reloads the session, replaces accounting, refetches open orders, and discards the pre-yield order rows. The position payload stored on the yield metadata is not applied there. The source assertion in the audit test checks that this function body does not call `update_position_authority_from_reconcile` and does not read `position_refresh`.

On a successful in-tick yield, the worker result does not copy `cooperative_yield`. The matrix below shows `boundary` empty for those rows even though the yield ran. The reconcile-level checkpoints do store it on the worker result. That is an observability gap in the same handoff, not a second safety defect.

## Production workload and the mock

The 2026-12-10 DOGEUSDT hold is measured production evidence: `setup_lock_hold_ms` 11402.95, four exchange writes, flat span 1194.84 ms, position-confirmation span 454.38 ms, worker tick span 9753.05 ms. The component split used for the reconstruction is the accounting already attached to that hold, not a new parse of the trace:

| Component | Reported ms | Evidence class |
| --- | ---: | --- |
| Seven position-list reads | 3111 | Production accounting for the hold |
| Four order-realtime reads | 1492 | Production accounting for the hold |
| Flat snapshot | 1195 | Measured span |
| Pre-tick open-order fetch | 1641 | Untraced gap between the flat span and the worker-tick trace |
| Execution list, history, instruments-info | 865 | Production accounting for the hold |
| Four exchange writes | 1328 | Production transport total |
| Local persistence and coordination | 1760 | Remainder to the 11403 ms hold |
| Hold | 11403 | Measured |

The mock keeps that phase order on an active `ORDER_CONFIRMED` session: flat, position confirmation, pre-tick open orders, then the four writes in order (conditional create, partial short TP, full long TP, full short SL). The last two are one protected Dynamic BE call. Sleeps use scale 0.02 of those reported milliseconds, plus a 20 ms mock amend body. A later open-order refetch sleeps 373 ms scaled (1492/4), labeled as a synthetic single-read share, not a traced span. These sleeps are not Bybit and they are not the production free-lock wall of 1334–1347 ms.

The four writes kept their order in every arrival that reached the tick, for both primary sides:

`conditional_create`, `partial_short_tp`, `full_long_tp`, `full_short_sl`

## Arrival matrix

Times are one measured mock sample, in milliseconds. `Wait` is lock wait until the amend acquires. `Total` adds the 20 ms mock body. `Worker` is the periodic reconcile. `Yield` is the checkpoint that actually handed off the lock. Position and order columns are mock REST-call counts, including the phantom-short position read and any post-yield refetch.

Long primary (`entry_limit`):

| Arrival | Wait | Total | Worker | Yield | Position reads | Order reads |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Immediately after lock acquisition | 2.19 | 22.89 | 150.66 | `before_pending_entry` | 2 | 1 |
| During the flat snapshot | 26.11 | 46.52 | 149.87 | `after_flat_reconcile` | 2 | 1 |
| During position confirmation | 11.28 | 31.85 | 149.38 | `after_position_confirmation` | 3 | 1 |
| During the pre-tick open-order fetch | 35.41 | 55.97 | 156.09 | `before_p1hfg` | 3 | 2 |
| During the authorized P1HFG write | 16.15 | 36.78 | 157.15 | `before_deferred_activation` | 3 | 2 |
| During write confirmation | 9.35 | 29.96 | 156.47 | `before_deferred_activation` | 3 | 2 |
| During Dynamic BE | 15.77 | 36.21 | 156.03 | `before_full_trade_closure` | 3 | 2 |
| Near completion, after the last checkpoint | 32.44 | 52.99 | 128.09 | none | 2 | 1 |

Short primary (`hedge_native_trigger`):

| Arrival | Wait | Total | Worker | Yield | Position reads | Order reads |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Immediately after lock acquisition | 2.19 | 22.65 | 148.99 | `before_pending_entry` | 2 | 1 |
| During the flat snapshot | 26.09 | 46.67 | 149.04 | `after_flat_reconcile` | 2 | 1 |
| During position confirmation | 11.24 | 31.89 | 148.66 | `after_position_confirmation` | 3 | 1 |
| During the pre-tick open-order fetch | 35.64 | 56.14 | 156.37 | `before_p1hfg` | 3 | 2 |
| During the authorized P1HFG write | 16.42 | 37.00 | 156.60 | `before_deferred_activation` | 3 | 2 |
| During write confirmation | 9.27 | 29.73 | 156.41 | `before_deferred_activation` | 3 | 2 |
| During Dynamic BE | 15.84 | 36.41 | 157.07 | `before_full_trade_closure` | 3 | 2 |
| Near completion | 32.42 | 52.87 | 128.41 | none | 2 | 1 |

A pending `EXCHANGE_ACCEPTED` session, with the amend registered during pending reconcile, yields at `after_pending_entry`. That is the P2 headline checkpoint. It is the right checkpoint for that shape. It is not the checkpoint an active confirmed session uses when the amend is already waiting at lock acquisition.

Stale session fields that the amend writes are reloaded. The trigger price moved from `0.04790` to `0.04810` in every arrival. The in-flight position read still saw `0.04790`; the post-yield refetch saw `0.04810`. The hedge probe defect below is separate from that price reload.

An amend that arrives after the single yield has been consumed waits for the rest of the tick. The second-amend test yields once at `before_pending_entry`, then a second amend registered during Dynamic BE waits until the worker finishes. The four writes still run once, in order.

## Before and after the current checkpoint

`after_pending_entry` is sufficient for an amend that arrives during pending reconcile. It is not the production long pole. On the active session the pending block does not run.

`before_pending_entry` is already implemented and is earlier. When the amend is pending at the first check, the handoff is about 2 ms in this mock and the worker then spends the rest of its ~150 ms after the amend has finished. No write is replayed. The priority-WS path can acquire during the gap because it uses the normal blocking lock and is not part of the periodic yield context.

An amend that arrives after `after_pending_entry` does not wait for the whole remaining tick unless the one-yield cap was already used, the amend is inside a protected section, or it arrives after `before_initial_tp_completion`. The matrix is that result: flat waits for the rest of the flat sleep, positions wait for the rest of the position sleep, open orders wait for the rest of that fetch and then yield before the four writes, and the BE amend waits for the protected legs rather than for the earlier phases.

## Concurrency

Re-executed in this audit, not only cited from the P2 status:

| Check | Result |
| --- | --- |
| One yield per tick, second amend waits | Passed. Boundary stays `before_pending_entry`. |
| Cross-setup isolation | A's yield does not release B's lock. B stays pending. |
| Write and confirmation stay inside P1HFG | Both arrivals yield only at `before_deferred_activation`, after both P1HFG writes are recorded. |
| Both Dynamic BE legs | An in-section yield probe returns nothing. Both `full_long_tp` and `full_short_sl` are recorded before `before_full_trade_closure`. The post-yield position refetch is after those two writes. |
| Price stale-state reload | Post-yield read sees the amended trigger. The in-flight read does not. |
| Position probe after a newer snapshot | Failed the safety property. See below. |
| P2 ownership, oldest request, cleanup, timeout, cancel, reacquire failure, priority WS, manual override, no duplicate write, no starvation | Re-executed as part of the 110-test run. No failure. |

The post-yield REST refresh does delay the next protective write by the amend hold plus the extra reads taken at that checkpoint. It does not delay a write that has already entered a protected section.

Measured against the same phase order with no amend (`test_protective_write_delay_is_one_handoff`, scale 0.02):

| Case | Result |
| --- | --- |
| No amend, first protective write | 67.12 ms into a 125.86 ms worker |
| Amend already waiting at lock acquisition | Protective write 23.07 ms later than the no-amend run. Order reads stay 1. |
| Amend during the open-order fetch | Protective write 30.73 ms later. Order reads go from 1 to 2. |
| Amend during Dynamic BE | Amend lock wait 15.76 ms. Both BE legs are already recorded before the refresh. |

Maximum observed protective-operation delay in this mock: **30.73 ms**. That is the open-order arrival. It is one mock amend body plus one extra synthetic order read, not the rest of the worker and not a production measurement. The BE path's protective legs were not delayed by the refresh.

## The position-probe defect

`fresh_positions_from_confirmed_snapshot` runs at line 366. The closure is installed at lines 366–387. `_yield_tick("before_p1hfg")` runs at line 389. On continuation, `process_p1hfg_tick` is still called with the original closure.

`resolve_long_position_for_hedge_tick` (`hlm_hedge_cancel_position_confirm_v1.py` lines 123–144) copies that probe over the accounting quantity. If the probed long is positive it returns `CONFIRMED_LONG_ACTIVE` and does not call `reconcile_positions`.

The audit test persisted a confirmed snapshot of long 100, yielded at `before_p1hfg`, and during the gap saved the snapshot as flat. After reacquire:

- accounting data source was `CONFIRMED_POSITION_SNAPSHOT`
- accounting `long_qty` was 0
- `fresh_positions_fn` still returned long 100
- `resolve_long_position_for_hedge_tick` returned `CONFIRMED_LONG_ACTIVE` with long 100
- the resolve call did not add a position read

So the session reload works, and the hedge decision ignores it. A priority fill that persists a new snapshot during the gap has the same shape: the worker can reload that snapshot into accounting and still hedge from the pre-yield probe.

## Candidate boundaries

No new checkpoint was added. Maximum one yield per tick stays the rule.

| Candidate | Verdict |
| --- | --- |
| `before_pending_entry` | Already implemented. Safe: no REST decision and no write exist yet. Reload session and preview. No write to replay. A priority fill can take the gap. This is the earliest useful point, and it already removes the flat, position, and tick work from the amend's wait when the amend is pending at acquisition. |
| `after_pending_entry` | Already implemented. Safe after pending reconcile returns. On an active confirmed session it is not an earlier point than `before_pending_entry`. |
| `after_flat_reconcile` | Already implemented. Safe only after flat returns. Flat can release and persist. Invalidating the flat snapshot is required, and the code reloads the session. Do not yield inside the flat call. |
| `after_position_confirmation` | Already implemented. Safe as a stopping point after the authority write. The refetch must not be treated as a new authority update: today it only replaces the local `long_qty` hint. |
| `before_p1hfg` | Already implemented and correctly placed before the hedge write. Unsafe in its current continuation because the position probe was captured earlier and is not rebuilt. Fix the continuation. Do not add a second checkpoint. |
| During flat, during a position read, during the open-order fetch, during P1HFG, during BE | Unsafe. The call has not finished a decision or a write. A completed read is not automatically a boundary. |
| Immediately after the pre-tick open-order fetch, before the tick preamble | Not implemented. It would still sit before phantom-short correction, post-fill reconcile, and the combined-BE calculation, all of which would have to be discarded and rerun. `before_p1hfg` already covers the amend before the protective writes. The mock wait for an amend during that fetch is the fetch itself, about 36 ms scaled, not the rest of the hold. A new checkpoint is not justified. |
| After `before_initial_tp_completion` | The remaining work is readiness and the audit append. The mock tail wait was about 32 ms of scripted readiness. Not a reason to add a checkpoint. |

## Regression

Command, from `dashboard/`, the previous 12-file P2 bundle plus `test_hlm_native_amend_latency_p3_audit_v1.py`:

**110 passed, 0 failed, 0 skipped, 71.68 s.**

The previous bundle's expected 88 tests are inside that 110. The new module contributed 22: 16 arrival rows (8 points, long and short), the pending-session checkpoint, the second-amend cap, cross-setup isolation, source order, the stale-probe demonstration, and the protective-delay bound. No existing assertion was weakened.

No test was skipped. No scenario in this list was left unverified. The stale-probe case is verified as a failure of the safety property, and the test asserts that current behavior so the defect stays visible.

## Modified files

- `dashboard/research_charts/tests/test_hlm_native_amend_latency_p3_audit_v1.py` (new, untracked)
- `research/hlm_real/HLM_V1_NATIVE_AMEND_LATENCY_P3_SAFETY_BOUNDARY_AUDIT.md` (this report, untracked)

No functional source file was edited.

## Git, process, and exchange writes

- Branch `hlm-real-chart-sync-long-exit-cleanup`.
- Local HEAD `2a5d4bea7902fef9c3d36275a156c717fd55faed`.
- `origin/hlm-real-chart-sync-long-exit-cleanup` is the same commit. The audit files are local only and have not been committed.
- Recovery tag `recovery-pre-hlm-native-amend-latency-p3-audit-20261211T0834Z` peels to that commit locally and on `origin`.
- Frozen baseline peel remains `0bc512921e5fec1934159dabde467fc3e5766864`.
- Production `dashboard.service` `ActiveState=active`, `MainPID=275824`, listener on `:3000` is that same pid. It was not restarted.
- Ports 3001 and 3002 were not touched.
- Exchange writes in this phase: zero. Validation used the isolated mock transport. P1HFG and Dynamic BE sync were test doubles. `reconcile_positions` was a test double. No production write flag was changed.

## What has to happen before browser integration

Correct the post-yield hedge probe so a protective decision cannot classify a position from the pre-yield closure after the session and the position read have changed. Keep the existing single yield. Do not add a checkpoint as that fix. Re-run the P3 stale-probe case against the corrected continuation, then stop again for authorization. Do not deploy and do not start a browser session from this audit.

`HLM_V1_NATIVE_AMEND_LATENCY_P3_SAFETY_BOUNDARY_AUDIT_COMPLETE`
