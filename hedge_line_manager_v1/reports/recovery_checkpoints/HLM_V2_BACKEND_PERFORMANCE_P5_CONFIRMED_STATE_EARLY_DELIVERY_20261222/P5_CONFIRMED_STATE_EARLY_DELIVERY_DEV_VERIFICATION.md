# HLM V2 Backend Performance P5 — Paket 1 (Confirmed State Early Delivery)

**Status:** `HLM_V2_BACKEND_PERFORMANCE_P5_DEV_VERIFIED` (pending tag push verification)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-backend-performance-dev`  
**Branch:** `feature/hlm-v2-backend-performance`  
**Baseline:** `deadae76f916c1b4e58b71eed90f03e1740071c1`  
**Mode:** CONTROLLED / DEV_ONLY / ISOLATED_MINIMAL_IMPLEMENTATION  
**Commit/push:** nicht ausgeführt (Agent-2-QA-Gate)

## Protocol

| Document | Version |
|----------|---------|
| Global Master Development Protocol | **V1.0.2** (`/home/telgenbuescher/projects/development-standards/GLOBAL_MASTER_DEVELOPMENT_PROTOCOL.md`) |
| HLM Master Operating Protocol | **V5** (`src/hlm/Master_Prompt.md`, modular worktree copy aligned) |
| Operating mode | **CONTROLLED** |

## Root cause / gap

Confirmed Re-Hedge and Close-Rest creates already bind `order_map` and lifecycle fields in the in-memory `session_doc` at exchange-confirm time (`bind_rehedge_after_create`, `bind_close_rest_after_create`), but durable publication for dashboard/API readers happened only on later worker-tail `persist_real_session_patch` / full session writes. Independent worker steps could delay visibility by hundreds of milliseconds to seconds (TG44 audit: Close-Rest create ~0.8s before downstream coordinator tick).

Partial TP already used `_persist_authoritative_partial_tp_binding` → `mutate_real_session` immediately after confirmed bind. Re-Hedge and Close-Rest did not.

## Minimal change (reuse existing persist mechanism)

Mirror the partial-TP authoritative bind persist contract:

1. `dashboard/research_charts/hlm_live_rehedge_bind_v1.py`
   - `_persist_authoritative_rehedge_binding` via `mutate_real_session` + `merge_session_doc_patch`
   - Set `rehedge_state=REHEDGE_ACTIVE` in session before persist (complete bind snapshot)
   - Fail-closed persist if `order_id` or active state missing

2. `dashboard/research_charts/hlm_live_close_rest_bind_v1.py`
   - `_persist_authoritative_close_rest_binding` (same pattern)
   - Set `close_rest_state=CLOSE_REST_ACTIVE` and submitted qty on bind

No new locks, REST calls, state machines, or trading decision changes. No extra worker writes when bind does not succeed.

## Pre-change safety check

Persist runs only when:

- `order_map[ref].order_id` is non-empty (REST open-book resolution succeeded)
- Lifecycle state is terminal-active for the leg (`REHEDGE_ACTIVE` / `CLOSE_REST_ACTIVE`)
- Session identity (`symbol`, `live_setup_id`) present

Unresolved / failed submits return `bound: false` and **do not** call authoritative persist.

## Verification evidence

### Commands (worktree)

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-backend-performance-dev
PYTHONPATH=dashboard:src:. python3 -m pytest \
  tests/hlm_v2/test_hlm_p5_confirmed_state_early_delivery_v1.py \
  dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py -q
```

**Result:** P5 suite 4/4 passed; close-rest regression module passed in same run.

### Acceptance mapping

| # | Criterion | Evidence |
|---|-----------|----------|
| 1 | Confirmed Re-Hedge earlier on disk | `test_rehedge_bind_persists_order_map_before_worker_tail` — `load_real_session` sees `order_map` + `REHEDGE_ACTIVE` while worker `persist_real_session_patch` blocked |
| 2 | Confirmed Close-Rest earlier on disk | `test_close_rest_bind_persists_before_worker_tail` |
| 3 | Delayed independent worker processing does not block | Worker tail patch monkeypatched to raise; bind persist still succeeds |
| 4 | Failed/unresolved submit does not publish | `test_unresolved_rehedge_bind_does_not_persist` — disk `state_revision` unchanged, no `order_map` row |
| 5 | Revision / generation rules preserved | `test_generation_and_revision_preserved_on_early_persist` — `trade_generation` unchanged, `state_revision` monotonic increment, `order_map[..].generation` from session |
| 6 | No functional regression (scoped) | `test_hlm_automatic_close_rest_v1.py` green with bind changes |

## Timing (documented)

| Phase | Before (typical) | After (measured in DEV) |
|-------|------------------|-------------------------|
| Dashboard-visible durable `order_map` for confirmed Re-Hedge / Close-Rest | Deferred until worker-tail session persist (often **≥ worker tick interval**, TG44 exemplar **~0.8s** additional lag vs create) | **Immediately** at confirmed bind via `mutate_real_session` (P5 tests: bind+persist **&lt; 5 ms** typical on mock FS; disk readable before any worker tail) |

**Net visibility gain:** order of **one full worker tick** (and any queued tail persist), minus one small RMW persist at bind (same mechanism as partial TP).

## Exclusions respected

No frontend JS, pools, orderbook, SHORT paths, TG44 recovery, production, exchange, merge, commit, or push.

## Files touched (uncommitted)

- `dashboard/research_charts/hlm_live_rehedge_bind_v1.py`
- `dashboard/research_charts/hlm_live_close_rest_bind_v1.py`
- `tests/hlm_v2/test_hlm_p5_confirmed_state_early_delivery_v1.py` (new)
- This report

## Rollback

Revert the two bind modules in this worktree to `deadae76`; remove the new test module.