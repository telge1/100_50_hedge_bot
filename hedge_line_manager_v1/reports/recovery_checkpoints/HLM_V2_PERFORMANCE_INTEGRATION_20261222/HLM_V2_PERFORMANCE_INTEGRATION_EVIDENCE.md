# HLM V2 Performance — Integration evidence

**Abschlussstatus:** `HLM_V2_PERFORMANCE_INTEGRATION_TECHNICAL_QA_COMPLETE_BROWSER_ACCEPTANCE_PENDING`  
**Verified candidate SHA:** `0c054a5a6cb52c1ebcf9f6af282dec0f70e3fffe`  
**Operating mode:** CONTROLLED · DEV_ONLY · APPROVED_INTEGRATION  
**Canonical baseline:** `deadae76f916c1b4e58b71eed90f03e1740071c1` (`hlm-v2` TG44 DEV_VERIFIED)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-performance-integration-dev`  
**Branch:** `feature/hlm-v2-performance-integration` (local only — **not pushed** as verified baseline)

## Remote parent verification

| Line | Remote ref | Expected | Verified |
|------|------------|----------|----------|
| Frontend | `origin/feature/hlm-v2-chart-performance-refresh-dev` | `6c51679a` | `6c51679afcb53c6ce3597214a1cc3e3fd91a815e` ✓ |
| Backend | `origin/feature/hlm-v2-backend-performance` | `fed940be` | `fed940bee5fc61a47006ccadc9097fb74448a586` ✓ |
| Canonical | `origin/hlm-v2` | `deadae76` | unchanged ✓ |

## Integration commit

| Field | Value |
|-------|--------|
| **Merge commit** | `d1992d87918071e9d4610a8fdef4d4d5445fe409` |
| **Parent 1 (frontend)** | `6c51679afcb53c6ce3597214a1cc3e3fd91a815e` |
| **Parent 2 (backend)** | `fed940bee5fc61a47006ccadc9097fb74448a586` |
| **Merge strategy** | Frontend fast-forward from `deadae76`; backend merge **no conflicts** |
| **Integration merge** | `d1992d87918071e9d4610a8fdef4d4d5445fe409` |
| **Evidence commit (local tip)** | `441f2ddc44508c10bfb3ce643fc1b00bacd7977d` |
| **Local tag** | `recovery-local-hlm-v2-performance-integration-candidate-20261222T1456Z` → `441f2ddc` |

Disk before worktree: ~56 GiB avail on `/` (no large runtime copies created).

## Packages included (P1–P8)

| Paket | Theme | Parent line |
|-------|--------|-------------|
| P1 | Symbol-scoped overlay refresh | Frontend `@ 8fce2935…6c51679a` |
| P2 | Real-state trailing FIFO | Frontend |
| P3 | Drag-end overlay retry | Frontend |
| P4 | Full display refresh without HTTP `worker_tick` | Frontend |
| P5 | Confirmed state early delivery (bind persist) | Backend `@ ec18cf24…fed940be` |
| P6 | Performance trace audit (**NO_CHANGE_VERIFIED**) | Backend docs |
| P7 | REST parallel snapshot reads | Backend |
| P8 | `/worker/status` event-loop offload | Backend |

## Productive files changed (`deadae76..integration`)

| Path |
|------|
| `dashboard/static/js/research/research_charts.js` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` |
| `dashboard/research_charts/api.py` |
| `dashboard/research_charts/hlm_live_close_rest_bind_v1.py` |
| `dashboard/research_charts/hlm_live_rehedge_bind_v1.py` |
| `dashboard/research_charts/hlm_live_orphan_entry_recovery_v1.py` |
| `src/hlm/exchange/bybit/rest/snapshot_compose.py` |
| `src/hlm/exchange/bybit/rest/independent_read_pair.py` |

(New tests + checkpoint evidence under `dashboard/tests/test_hlm_chart_p*.js`, `tests/hlm_v2/test_hlm_p5_*`, `tests/hlm_v2/test_hlm_p7_*`, `test_hlm_worker_status_event_loop_offload_v1.py`, and package report dirs.)

## Regression results (integration worktree)

### Frontend P1–P4 (node)

```text
test_hlm_chart_p1_symbol_scoped_refresh_v1.js  OK
test_hlm_chart_p2_real_state_trailing_v1.js    OK
test_hlm_chart_p3_drag_end_overlay_retry_v1.js OK
test_hlm_chart_p4_confirmed_state_refresh_v1.js OK
```

### Backend P5–P8 (pytest)

```text
tests/hlm_v2/test_hlm_p5_confirmed_state_early_delivery_v1.py  4 passed
tests/hlm_v2/test_hlm_p7_rest_parallelization_v1.py          4 passed
dashboard/.../test_hlm_worker_status_event_loop_offload_v1.py  4 passed
Total dedicated perf suites: 12 passed
```

### HLM-V2 / TG44-adjacent (pytest selection)

| Suite | Result |
|-------|--------|
| `test_exchange_bybit_rest_snapshot_compose.py` + TG32 flat reconcile + WS/REST bridge + central post-fill + automatic close-rest + router registered | **40 passed, 1 failed** (see below) |
| TG44 amend-fill / pending-intent / partial-tp retirement (3 modules) | **35 passed** |
| `test_hlm_p1hfld_real_hedge_dispatch_v1.py` (full module) | **11 passed, 3 failed** (baseline-class) |
| Pool smoke (`test_frozen_pool_kernel_v1.py` + `test_chart_scanner_pools_v1.py`) | **25 passed, 15 failed** — **identical** on `deadae76` and `0c054a5a` (see independent QA) |

## Failures — classification

### A. Pre-existing / environmental (not introduced by integration merge)

| Test | vs `deadae76` | Notes |
|------|---------------|--------|
| `test_hlm_p1hfld_real_hedge_dispatch_v1.py` (3 tests) | Same on frontend line @ P4 | duplicate-wake, trigger-crossed, `MagicMock` fault-injection — **not fixed** |
| `test_frozen_pool_kernel_v1.py` (4) + `test_chart_current_t_parity` | **FAIL on backend-only** `fed940be` as well | pool/env parity — **not integration regression** |

### B. Approved frontend change vs outdated static gate (**not a merge defect**)

| Test | Cause |
|------|--------|
| `test_hlm_p5a_ensure_real_poll_cadence_v1.py::test_refresh_coalescing_unchanged` | Expects legacy `if (_realStateInFlight) return _realStateInFlight`; **P2** replaced with `mergeRealStateTrailingIntent` — intentional; passes P2 node suite |

### C. New failures vs canonical `deadae76`

**None identified** beyond (A) baseline-class and (B) obsolete P5a assertion relative to approved P2.

## Pending (explicitly not claimed)

- Dashboard / multi-pane / pool **browser** acceptance (P1–P4)
- Live REAL performance measurement (P6 trace inventory is DEV-only; P7/P8 mock timings)
- Production `:3000` deploy
- Independent integration QA sign-off
- DEV_VERIFIED release tag / merge to `hlm-v2`

## Worktree isolation

- Created new worktree only; **no** edits to `hlm-v2-backend-performance-dev`, chart-performance canonical root worktree, or `hlm-v2` branch tip.

**Technical QA complete:** see `HLM_V2_PERFORMANCE_INTEGRATION_TECHNICAL_QA_COMPLETE.md`