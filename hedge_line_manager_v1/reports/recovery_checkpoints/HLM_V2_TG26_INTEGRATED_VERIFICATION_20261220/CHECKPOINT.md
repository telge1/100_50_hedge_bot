# HLM V2 TG26 FINAL QA — integrated verification evidence

**Date (UTC):** 2026-12-20  
**Assignment:** TG26 FINAL QA — CONTROLLED  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**

| Role | Git SHA | Note |
|------|---------|------|
| **Production (unchanged)** | `00a2a665` | No deployment performed |
| **Candidate (hlm-v2)** | `2a8b5ba3` | TG26-B Re-Hedge accounting completion atop TG26-A |

## Scope executed

1. Harness / E2E tooling only (no HLM trading-path application changes)
2. Three **independent** browser drag gates (`tg26_browser_drag_qa.mjs`, ports 3231–3233)
3. TG26 + related pytest battery
4. TG24-B bisect on `00a2a665`, `7892a8a4`, `2a8b5ba3`
5. P4C fixture drift + Re-Hedge worker accounting (TG26-B + P4C attempt)

## Browser drag QA (isolated mock OM)

**Evidence:** `TG26_BROWSER_DRAG_QA.json` · `TG26_BROWSER_DRAG_QA_RUN.log`

| Test | Result | Notes |
|------|--------|--------|
| Initial LONG TP | **PASS** | `trading_stop_delta: 1`, `accepted_drags: 1`; second drag correctly blocked `initial_tp_submit_in_flight_or_pending_rest` |
| BE LONG TP | **PASS** | `trading_stop_delta: 3`, `real_exit_drag` ok |
| BE SHORT SL | **PASS** | `trading_stop_delta: 3`, `real_exit_drag` ok |

Harness fixes (local, uncommitted): production-shaped TG26 seed (`/api/research/e2e/seed-tg26-integrated`), accounting dict on session, `ColsFakeOM` positions + trading-stop, E2E JSON sanitize for `HlmAccountingState` in `live_drag` responses, exception body on 500.

## Automated pytest (candidate `2a8b5ba3`)

**Evidence:** `TG26_PYTEST_BATTERY.txt`

| Module | Result |
|--------|--------|
| TG26-A (3) | **PASS** |
| TG26-B (4) | **PASS** |
| TG22 (8) | **PASS** |
| TG24-A | **PASS** |
| amend rebound | **PASS** |
| drag role isolation | **PASS** |

**Not claimed:** `test_p1d_unified_line_lifecycle` — pre-existing FAIL on `00a2a665` (`entry_only` / empty `action_lines`).

## TG24-B bisect (`test_server_editable_flag_and_frontend_drag_routes_operator_amend`)

**Evidence:** `TG24B_BISECT.txt` · `TG24B_WORKSPACE_NOTE.txt`

| SHA | Clean worktree | Canonical root |
|-----|----------------|----------------|
| `00a2a665` | **PASS** | — |
| `7892a8a4` | **PASS** | — |
| `2a8b5ba3` | **PASS** | **FAIL** if gitignored production preview JSON present (`chart_line_unified.hedge_action: re_hedge_50`) |

**Conclusion:** **Not a candidate regression.** Workspace-local preview artifact; bisect clean trees pass at all three SHAs.

## P4C Re-Hedge worker sequence

**Evidence:** `P4C_FIXTURE_STATUS.txt`

| Item | Status |
|------|--------|
| Committed `hedge_trigger_crossed_block` monkeypatch path | **ERROR** (obsolete `hlm_hedge_execution_v1` target on `2a8b5ba3`) |
| Retarget to `hlm_hedge_lifecycle_v1` (working-tree fixture fix) | Setup runs; cooperative-yield **arm timeout** — full P4C place/fill **NOT PASS** |
| TG26-B accounting unit chain | **PASS** |

## Production / REAL

- **No production deployment**
- **No REAL exchange orders**
- Production remains **`00a2a665`**

## Verdict (honest)

| Area | Status |
|------|--------|
| TG26-A routing (pytest) | **PASS** |
| TG26-B Re-Hedge accounting (pytest) | **PASS** |
| Browser Initial TP + BE exits (mock harness) | **PASS** (3/3 independent) |
| TG24-B candidate regression | **NOT REPRODUCED** on clean SHAs |
| P4C full worker integration | **NOT VERIFIED** (fixture infrastructure broken on candidate) |
| Production promotion | **NOT AUTHORIZED** |

## TG26 final gate (2026-12-20 addendum — new only)

| Gate | Result | Evidence |
|------|--------|----------|
| Initial LONG TP second browser amend | **PASS** | `TG26_FINAL_GATE_INITIAL_TP_SECOND_AMEND.json` (`trading_stop_delta: 2`, confirmed `0.05024` → `0.05029`) |
| Re-Hedge worker + BE amendments | **PASS** | `TG26_FINAL_GATE_REHEDGE_WORKER.txt` · `test_hlm_tg26_final_gate_rehedge_worker_integration_v1.py` |

**STOP** — production promotion not authorized.