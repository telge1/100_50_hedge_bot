# TG28-B2 final browser verification report (2026-12-20)

## Protocol

| Item | Value |
|------|--------|
| Global Master Development Protocol | **V1.0.2** |
| HLM Master Operating Protocol | **V5** |
| Mode | **CONTROLLED** |
| Candidate | **`772058771c9229922b2fe03b77f3fcb8e6440e79`** (`77205877`) |
| Branch | `hlm-v2` |
| Production | **None** (STOP) |
| REAL exchange orders | **None** (isolated COLS harness + `ColsFakeOM` / `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`) |

## Verdict

### **BLOCKED** — browser pointer regression matrix not executed

Decisive operator browser acceptance (three consecutive amendments × Initial TP, BE LONG TP, BE SHORT SL with full per-drag checks) **did not complete**. Isolated E2E seed failed before any pointer drag could run.

## What was attempted

1. **Evidence runner** (read-only test artifact, not product code):  
   `tg28_b2_browser_verification.mjs` in this checkpoint directory  
   - Operator-workflow shell + chart pointer simulators (`simulateUserDrawingDragRelease` / `simulateHlmExitDragRelease`)  
   - Preview state from **`GET /api/research/hlm/live/preview?finalize=light`** + `renderLivePreviewState` (no extra `__HLM_REAL_SESSION_*` injection)  
   - Concurrent lightweight polling (`preview` + `hlm/status`) during drags  
   - Planned: exchange-block rollback instance, partial TP reference drag  

2. **Existing gates** (same harness family):  
   - `hedge_line_manager_v1/tools/tg26_integrated_browser_e2e.mjs`  
   - `hedge_line_manager_v1/tools/tg26_browser_drag_qa.mjs`  

### Environment (required for harness)

```bash
export HLM_E2E_PYTHON=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/.venv_test/bin/python3
export HLM_DEV_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev
export HLM_DEV_MODE=1
```

Node: `/home/telgenbuescher/.nvm/versions/node/v22.12.0/bin/node` from `hedge_line_manager_v1/tools` (Playwright installed locally).

### Reproduce

```bash
cd hedge_line_manager_v1/tools
cp ../reports/recovery_checkpoints/HLM_V2_TG28_B2_BE_EXIT_DRAG_SESSION_MUTATE_20261220/tg28_b2_browser_verification.mjs ./tg28_b2_browser_verification_run.mjs
TG28_B2_CANDIDATE_SHA=77205877 TG28_B2_E2E_PORT=3241 \
  /home/telgenbuescher/.nvm/versions/node/v22.12.0/bin/node tg28_b2_browser_verification_run.mjs
```

Evidence JSON: [`BROWSER_VERIFICATION_EVIDENCE.json`](BROWSER_VERIFICATION_EVIDENCE.json)

## Blocker (root cause for browser STOP)

**`POST /api/research/e2e/seed-tg26-integrated`** returns:

```json
{"ok": false, "error": "'str' object has no attribute 'get'"}
```

Observed on candidate **`77205877`** for `phase: initial_long_tp` and `be_exits`. Same failure on `tg26_browser_drag_qa.mjs` (all three cases). No pointer drag steps ran; no amendment-series evidence collected.

This is an **E2E harness / seed-path failure**, not a successful browser run that contradicted TG28-B2 behavior. **No application code was changed** during this verification assignment.

Secondary harness issue during bring-up (fixed in evidence runner only): wrong repo root when executing a copied script from `tools/` (documented in runner via `repoRootFromHere()`).

## Automated checks (completed — not a substitute for browser PASS)

```bash
dashboard/.venv_test/bin/pytest \
  dashboard/research_charts/tests/test_hlm_tg28_a_exit_drag_reconcile_classification_v1.py \
  dashboard/research_charts/tests/test_hlm_tg28_b_initial_long_tp_operator_session_mutate_v1.py \
  dashboard/research_charts/tests/test_hlm_tg28_b2_be_exit_drag_session_mutate_v1.py -q
```

**16 passed** at `77205877`.

Includes:

- Worker revision race / `mutate_real_session` (Initial TP + BE)  
- Independent BE leg persistence  
- Exit-service `success` aligned with `real_exit_drag` (exchange-block semantics)

## Matrix vs assignment (honest status)

| Requirement | Status |
|-------------|--------|
| Initial LONG TP — 3 consecutive browser amendments | **Not run** (seed blocked) |
| BE LONG TP — 3 consecutive browser amendments | **Not run** |
| BE SHORT SL — 3 consecutive browser amendments | **Not run** |
| Per-amend: pointer down/up, routing, server OK, mock exchange price, `exit_legs`/revision, chart=exchange, draggable, other leg unchanged | **Not collected** |
| Normal concurrent worker activity | Poll-only substitute planned; **not reached** |
| No artificial flush/prepare/refresh/injected flags/worker suspend | Runner designed accordingly; **not executed** |
| Partial TP / Re-Hedge lifecycle compare | **Not run** (seed blocked) |
| Rollback on exchange rejection (browser) | **Not run**; disarmed-harness path planned |
| Preserve TG28-A / B / B2 code | **Yes** (read-only verification) |

## Recommendation

1. **Unblock E2E seed** on `hlm-v2` @ `77205877` (or document operator-approved harness fix) — then re-run this checkpoint runner or `tg26_browser_drag_qa.mjs` with full matrix.  
2. Until browser seed passes, **TG28-B2 remains dev-pytest verified only** (`HLM_V2_TG28_B2_BE_EXIT_DRAG_SESSION_MUTATE_DEV_VERIFIED_20261220`); **not** personally browser-verified.  
3. **No production deployment.**

**STOP** per assignment scope.