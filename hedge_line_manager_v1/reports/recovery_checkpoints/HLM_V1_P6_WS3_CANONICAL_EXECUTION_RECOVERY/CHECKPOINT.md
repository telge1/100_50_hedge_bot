# HLM V1 P6-WS-3 — Canonical execution recovery

## Scope

- Canonical `execution.linear` + REST `/v5/execution/list` ingestion through existing merge book and worker ledger.
- Accounting deficit detection from P6-WS-2 owned order `cumExecQty` vs ledger (no fabrication).
- Order/position lifecycle decoupled from execution WS for priority wake where safe.
- Three-topic private WS target (`position.linear`, `order.linear`, `execution.linear`).

## tg18 root cause (established)

- Exit-only REST paths (`hlm_long_exit_evidence_v1` / `hlm_long_exit_rest_recovery_v1`) never fed MAIN_LONG_OPEN entry fills.
- tg18: position + order WS present; execution WS absent; REST list had fill ~12:56:44Z; worker ledger empty.
- Additional drift class: persisted exec dedupe without matching ledger fill blocked re-apply (`duplicate`); `reconcile_recovery_exec_state` clears dedupe/merge flags when fill missing.

## Data flow

1. `order.linear` → order authority → owned observation + lifecycle.
2. `accounting_deficit_for_owned_order` → `recover_owned_order_executions` → `fetch_execution_list_result` (paginated).
3. `classify_raw_execution(source=full)` → `ExecutionMergeBook.ingest_raw_execution` → `HlmWorkerEngine._try_apply` → ledger + dedupe + durable fills.
4. Duplicate path: same execId via WS, REST, or recovery coalesces via merge book + `PersistedExecDedupe`.

## Priority wake

- `priority_wake_hint_from_order_result` on owned Filled / cumulative progress (not Untriggered).
- `schedule_order_lifecycle_wake` in autonomous worker; bridge invokes after order ingest batch.

## Fast execution

- `HLM_WS_FAST_EXECUTION_ENABLED=1` retains `execution.fast.linear` during 3A verification.
- Default after 3B: three topics only; full execution + order lifecycle wakes cover focused tests.

## SHORT integration contract (shared path)

- Same modules: `hlm_worker_execution_accounting_recovery_v1`, `hlm_order_priority_wake_v1`, bridge hooks, merge book.
- Resolve `positionIdx` from owned order observation when REST/WS rows omit it; use `hlm_direction_ws_contract_v1.DirectionProfile` for primary/hedge idx — no separate SHORT ledger.
- Do not arm SHORT REAL writes until operator authorizes on SHORT worktree.

## Deferred (P6-WS-4)

- False-flat retirement and full flat reconcile authority remain unchanged.

## Validation

- `test_hlm_p6_ws3_execution_recovery_v1.py` (+ P6-WS-1/2 regressions).