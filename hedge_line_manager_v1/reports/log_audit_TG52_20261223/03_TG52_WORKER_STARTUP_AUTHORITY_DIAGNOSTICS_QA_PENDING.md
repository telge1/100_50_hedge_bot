# HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS — QA_PENDING

**Marker:** `HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_QA_PENDING`  
**Mode:** CONTROLLED / DEV_ONLY / OPERATOR_APPROVED_DIAGNOSTICS_ONLY  
**Baseline (unchanged):** `23353e0e261bc898e3e58c7ed526f4b3d453960f` · tag `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_FULL_RUNTIME_20261223`  
**Implementation worktree (uncommitted):** `/home/telgenbuescher/projects/hlm-v2-worker-startup-authority-diagnostics-wt-20261223`  
**Branch:** `dev/hlm-v2-worker-startup-authority-diagnostics-20261223`  
**Production root:** not modified · **No commit** · **No deploy** · **No restart** · **No exchange writes**

---

## Changed files (3)

| File | Role |
|------|------|
| `src/hlm/reconciliation/post_fill_reconcile.py` | Post-fill reconcile trace payload enrichment (optional `reconcile_trace_diagnostics`) |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | Bridge passes evaluated block terms; tick outcome diagnostics (persist + startup authority) |
| `dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py` | Trace-field coverage on `snapshot_current` skip path |

**Diff stat vs `23353e0e`:** 3 files, +184 / −5 lines  
**Full diff:** `git -C /home/telgenbuescher/projects/hlm-v2-worker-startup-authority-diagnostics-wt-20261223 diff 23353e0e`

---

## A — Post-fill reconcile trace fields (`post_fill_rest_reconcile_started`)

Emitted on:

1. **`snapshot_current` early return** — `attempt: 0`, `reconcile_skipped: true`, `skip_or_reconcile_reason: "snapshot_current"`
2. **REST reconcile loop** — `reconcile_skipped: false`, `skip_or_reconcile_reason` one of `applied_execution_ids` | `fresh_rest_required` | `retry_pending_reconcile` | prior `out.reason`

**Merged from bridge** (`reconcile_trace_diagnostics`, values = bridge-evaluated OR terms, not recomputed in reconcile):

| Field | Meaning |
|-------|---------|
| `startup_authority_pending` | `not st.has_startup_authority(tick_trade_generation)` |
| `unresolved_pa_persist_fault` | `unresolved_pa_persist_fault_for_setup(...) is not None` |
| `pa_economics_latched` | Worker latch / durable PA / setup latch / unresolved fault composite (unchanged bridge expression) |
| `durable_pa_persist_failure` | `durable_pa_persist_failure_blocks_worker_economics(sess_doc)` |
| `block_snapshot_current` | OR of the four terms above (same variable passed to `block_snapshot_current=` kwarg) |
| `entry_snapshot_status` | `confirmed_position_snapshot.status` at reconcile entry |
| `entry_snapshot_ledger_revision` | snapshot `ledger_revision` at entry |
| `current_ledger_revision` | `st.accounting.ledger_revision` at entry |
| `entry_snapshot_ledger_revision_matches` | equality of entry snapshot rev vs current ledger rev |
| `new_execution_ids_count` | `len(applied_exec_ids)` |
| `new_execution_ids` | list of applied execution IDs this tick |

**Functional behavior:** `block_snapshot_current` decision path unchanged (same boolean, refactored to named variable only). No extra REST, saves, or guards.

---

## B — Session persist tick outcome (`session_persist_diagnostics`)

On every full worker tick return (`tick_out`) and `ws_ingest_only` return (`ingest_out`):

| Field | When |
|-------|------|
| `persist_not_required` | default `true` until a persist branch runs |
| `persist_successful` | `true` after successful `persist_real_session_patch` in recovery or main durable path |
| `persist_failed` | `true` on stale revision or `RealSessionPersistError` (unchanged `except: pass` / re-raise paths) |
| `stale_revision_conflict` | `true` on `HlmSessionRevisionStaleError` |
| `error_class` | exception type name when persist failed |

Persist branches instrumented: PA economics recovery patch path; main `applied_exec_ids || confirmed` session patch path. Exception handling logic unchanged.

---

## C — Startup authority tick outcome (`startup_authority_diagnostics`)

On every `tick_out` / `ingest_out` (after `economics_blocked` computed):

| Field | Meaning |
|-------|---------|
| `authority_before_tick` | `st.has_startup_authority(tick_trade_generation)` before mark attempt |
| `authority_after_tick` | after `_maybe_mark_startup_authority_after_durable_persist` + economics gate |
| `startup_authority_marked` | `true` if `mark_startup_authority_established` ran this tick |
| `startup_authority_pending_before_tick` | same as bridge `startup_authority_pending` |
| `startup_authority_pending_after_tick` | `not authority_after_tick` |
| `startup_authority_skipped` | `true` when mark path returned early |
| `skip_mark_reason` | `session_durable_persist_not_ok` \| `post_fill_reconcile_not_confirmed` \| `no_confirmed_snapshot` \| `pa_persist_failure_blocker` \| `already_established` |
| `trade_generation` | `tick_trade_generation` |
| `economics_blocked` | final `economics_blocked` for tick |

Startup-authority **guard / mark logic unchanged** — diagnostics only on existing early-return branches.

---

## Example trace / outcome shapes (illustrative)

**`snapshot_current` skip (trace hook payload fragment):**

```json
{
  "event_type": "post_fill_rest_reconcile_started",
  "attempt": 0,
  "reconcile_skipped": true,
  "skip_or_reconcile_reason": "snapshot_current",
  "startup_authority_pending": false,
  "block_snapshot_current": false,
  "entry_snapshot_status": "confirmed",
  "entry_snapshot_ledger_revision": 14,
  "current_ledger_revision": 14,
  "new_execution_ids_count": 0
}
```

**Blocked reconcile (`block_snapshot_current: true`, loop entry):**

```json
{
  "event_type": "post_fill_rest_reconcile_started",
  "attempt": 1,
  "reconcile_skipped": false,
  "skip_or_reconcile_reason": "fresh_rest_required",
  "startup_authority_pending": true,
  "block_snapshot_current": true,
  "new_execution_ids_count": 0
}
```

**Tick outcome fragment (persist failure + skipped mark):**

```json
{
  "session_persist_diagnostics": {
    "persist_not_required": false,
    "persist_successful": false,
    "persist_failed": true,
    "stale_revision_conflict": true,
    "error_class": "HlmSessionRevisionStaleError"
  },
  "startup_authority_diagnostics": {
    "authority_before_tick": false,
    "authority_after_tick": false,
    "startup_authority_marked": false,
    "startup_authority_skipped": true,
    "skip_mark_reason": "session_durable_persist_not_ok",
    "trade_generation": 52,
    "economics_blocked": true
  }
}
```

---

## Verification

### Minimal diff

Only the three files listed above; no guard, accounting, ledger, SSE, or state-machine edits.

### Tests executed (once)

From diagnostics worktree `dashboard/` with worktree `src` first on `PYTHONPATH`:

```bash
PYTHONPATH="/home/telgenbuescher/projects/hlm-v2-worker-startup-authority-diagnostics-wt-20261223/src:$PYTHONPATH" \
  python3 -m pytest research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py -q
```

**Result:** **10 passed** (includes new `test_snapshot_current_skip_trace_includes_block_diagnostics` proving block fields on skip trace).

**Worker lifecycle module (reference):**

```bash
PYTHONPATH=".../src:$PYTHONPATH" \
  python3 -m pytest research_charts/tests/test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py -q
```

**Result:** 4 failed, 1 passed at baseline **and** with diagnostics candidate — failures match pre-change (`HlmSessionRevisionStaleError`, trade_generation assertions). **Not attributed to this diagnostics diff** (verified by stashing candidate and re-running `test_scenario_a_stale_without_sync_then_fixed` on pristine `23353e0e` tree — same failure).

### Functional equivalence vs baseline

- `block_snapshot_current` expression bitwise identical (variable extraction only).
- Reconcile skip/loop branches and return dict keys unchanged except trace payloads.
- Persist `try/except` behavior preserved (`pass` / re-raise unchanged).
- Startup authority mark conditions unchanged.

### Trace availability on edge paths

| Path | Evidence |
|------|----------|
| `snapshot_current` skip | Unit test captures `post_fill_rest_reconcile_started` with `reconcile_skipped` + bridge terms |
| Persist stale / `RealSessionPersistError` | `session_persist_diagnostics` set in existing `except` blocks (static + outcome keys always on tick return) |
| Startup mark skipped | `skip_mark_reason` set on each existing early `return` in `_maybe_mark_startup_authority_after_durable_persist` |

---

## Expected logging cost

- **Per tick with post-fill reconcile:** 0–1 extra `post_fill_rest_reconcile_started` on `snapshot_current` skip (previously silent); loop `started` events gain ~15 small JSON fields (booleans, ints, short id list).
- **Per worker tick return:** two small dicts on API/tick outcome (`session_persist_diagnostics`, `startup_authority_diagnostics`) — ~10 keys each, no new trace sink or files.
- **No** additional REST round-trips, session saves, or background tasks.

---

## QA gate

- **Independent QA (initial):** **BLOCKED** — see `04_TG52_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_QA_BLOCKED.md` (tick diagnostics not in JSONL).
- **JSONL correction:** `05_TG52_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_JSONL_FIX_QA_PENDING.md` — **do not commit** until operator QA pass on combined candidate.
- **RCA follow-up:** use live traces to confirm which `block_snapshot_current` term(s) correlate with redundant REST; guard change remains **not approved**.

**HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_QA_PENDING** (superseded for JSONL sink by marker **`HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_JSONL_FIX_QA_PENDING`**)

STOP.