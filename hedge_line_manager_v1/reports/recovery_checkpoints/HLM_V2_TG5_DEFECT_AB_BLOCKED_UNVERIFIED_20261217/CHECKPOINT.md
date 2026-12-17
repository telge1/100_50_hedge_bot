# HLM V2 TG5 Defect A/B — BLOCKED_UNVERIFIED

**Status:** Implementation **stopped** by operator — not part of personally verified REAL baseline.  
**Classification:** `BLOCKED_UNVERIFIED` — offline TG5 regression tests pass; nine-step chain integration **regresses**.

## Commits (feature/hlm-modular-v2-v1)

| SHA | Scope |
|-----|--------|
| `02967df1` | **Offline verified** — `HLM_V2_FULL_TRADING_CHAIN_OFFLINE_VERIFIED` lineage (`test_long_primary_complete_trading_chain_integration_v1`) |
| `115dcd79` | Defect **A** candidate — Close Rest after Partial TP (`hlm_live_exit_order_coordination_v1.py`) |
| `b98c002a` | Defect **A+B** candidate — flat accounting convergence + reconciliation ports |

**Recovery tags (pushed):** `recovery-pre-hlm-v2-tg5-defect-ab-20261217T1205Z` → `02967df1`; `recovery-post-hlm-v2-defect-a-20261217T1210Z` → `115dcd79`; `recovery-post-hlm-v2-defect-ab-20261217T1210Z` → `b98c002a`.

## Chain regression (functional)

**Test:** `tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py`  
**First failing step at `b98c002a`:** `7_hedge_coordination_cycle_1` — Close Rest cancel blocked by `pending_intent_in_flight:tc-CLOSE_REST_CANCEL-*` after Defect A keeps Close Rest active through post–Partial-TP P1HFG coordination.

**Baseline `02967df1`:** same test **passes** (~13s).

## WIP evidence (not applied)

| Artifact | Description |
|----------|-------------|
| `UNVERIFIED_WIP_EVIDENCE.patch` | Exported from `git stash` (`operator-review-evidence-uncommitted`) — includes **unauthorized** `close_rest_retained_after_partial_tp` pop and **invalid** duplicate `finalize_pending_intent_from_submit_out` fragment in `hlm_live_rehedge_coordination_v1.py` |

**Do not** `git stash pop` or apply patch without operator approval.

## Local stash

Stash entry may still exist: `git stash list` → `operator-review-evidence-uncommitted`. Durable copy is this patch file.