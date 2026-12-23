# HLM_V2_TG53_WORKER_STARTUP_AUTHORITY_LIFETIME_FIX — QA_PENDING

- **Marker:** `HLM_V2_TG53_WORKER_STARTUP_AUTHORITY_LIFETIME_FIX_QA_PENDING`
- **Mode:** CONTROLLED / DEV_ONLY / APPROVED_MINIMAL_CORRECTION (Plan B, Option 2)
- **Protocols:** Global **V1.0.2** · HLM Master **V5**
- **Parent (Plan A frozen):** `d2ef4c96d16ccee83dc0658c4c5725f04b81a740` (**R12**)
- **Branch / worktree:** `dev/hlm-v2-tg53-worker-startup-authority-lifetime-20261223` @ `/home/telgenbuescher/projects/hlm-v2-tg53-worker-startup-authority-lifetime-wt-20261223`
- **Coordination:** `development-standards` @ `ca87dd7` (**R13** active)
- **Production root:** not modified · **No commit** · **No deploy** · **No restart** · **No exchange writes**

## Root cause (binding, pre-approved)

Per-tick `get_engine()` constructs a new `HlmWorkerEngine` and `WorkerSetupState`; `startup_authority_established_generation` was RAM-only on the short-lived `st`, so `startup_authority_pending` stayed true and `block_snapshot_current` blocked the `snapshot_current` skip on every tick (TG53: 15× REST reconciles with confirmed snapshot + matching ledger).

## Implemented correction (Plan B Option 2 only)

| File | Change |
|------|--------|
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | Process-bound `_STARTUP_AUTHORITY_GENERATIONS` keyed `SYMBOL:base_setup`; seed after `ensure_setup` only when TG matches stored generation (TG not `None`); stale TG cleanup on mismatch; record owner after existing durable-persist + confirmed reconcile mark path only |
| `dashboard/research_charts/hlm_worker_engine_v1.py` | `retire_setup_trade_state`: clear `startup_authority_established_generation` |

**Unchanged:** fresh `get_engine` per tick, disk ledger reload, four `block_snapshot_current` terms, PA/durable gates, mark conditions, frontend (Plan A), SHORT.

**Diff size:** 2 runtime files, +52 lines (worktree vs parent `d2ef4c96`).

## Tests executed (isolated worktree)

```text
pytest dashboard/research_charts/tests/test_hlm_tg53_worker_startup_authority_lifetime_v1.py  → 8 passed
pytest tests/hlm_v2/test_worker_startup_authority_v1.py  → 8 passed
pytest dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py  → passed
pytest dashboard/research_charts/tests/test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py  → passed
```

New module `test_hlm_tg53_worker_startup_authority_lifetime_v1.py` — **no** permanent-engine `get_engine` mock; two-tick `snapshot_current` skip with distinct engine instances; TG change; TG `None`; process-owner clear; retire + owner cleanup; ledger disk reload; PA fault priority.

## Evidence vs baseline (intended effect)

| Check | Result |
|-------|--------|
| `get_engine` calls per tick | Unchanged (still one new engine per tick; tests count ≥2 across two ticks) |
| Accounting / ledger reload | Unchanged (disk persist + `_load_fills` between ticks verified) |
| First tick REST reconcile when pending | Preserved |
| Second tick `snapshot_current` when authority + match | Observed (`reason=snapshot_current`, `block_snapshot_current=false`) |
| Trading / PA / durable regression suites | Existing startup-authority + diagnostics JSONL tests green |

No live wall-clock savings claimed.

## QA gate

Independent QA (`11_…`): runtime **PASS**; resilience suite **BLOCKED** (test isolation only).

Follow-up test isolation fix: `12_TG53_STARTUP_AUTHORITY_TEST_ISOLATION_FIX_QA_PENDING.md` — marker `HLM_V2_TG53_STARTUP_AUTHORITY_TEST_ISOLATION_FIX_QA_PENDING`.

**STOP** — await independent re-verification before commit.