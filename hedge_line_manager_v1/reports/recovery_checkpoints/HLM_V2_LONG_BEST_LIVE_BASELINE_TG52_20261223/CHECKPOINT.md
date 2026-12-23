# HLM_V2_LONG_BEST_LIVE_BASELINE_FULL_RECOVERY_CHECKPOINT

**Status:** `HLM_V2_LONG_BEST_LIVE_BASELINE_FULL_RECOVERY_VERIFIED` (pending remote tag verify after push)  
**Protocol:** Global V1.0.2 · HLM V5 · CONTROLLED · OPERATOR_APPROVED_RECOVERY_CHECKPOINT · **NO_FUNCTIONAL_CHANGES**  
**Live observation:** TG51-tagged trade (2026-12-23); retirement → **TG52** idle (see TG52 RCA)  
**Tag name:** `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223`

## Production inventory (read-only)

| Item | Value |
|------|--------|
| Production Git pointer (LONG worktree) | `e3e64f03` (TG50 DEV_VERIFIED); dirty unrelated edits **not** adopted |
| :3000 served JS | TG50 `da5c1508…`, `baa6fd21…` |
| Effective runtime | **287** HLM Python modules + 2 JS match recovery branch after reconstruction |
| Disk vs `e3e64f03` alone | **11** paths required `f35a099d` bytes (+ `hlm_dashboard_state_events_v1.py` absent on `e3e64f03`, added from R1) |
| Cumulative 30-path list (20261212) | **0 missing** on disk |
| Cumulative 7-path byte deploy | **7/7 OK** on disk |
| Health (inventory) | **200** |
| MainPID at inventory | `2192570` (REAL armed — **no** restart in this assignment) |

## Recovery branch reconstruction

- Branch: `recovery/hlm-v2-long-best-live-baseline-20261223`
- Base commit: `e3e64f03`
- Overlay: `git checkout f35a099d --` for 11 production modules (supplements + `hlm_dashboard_state_events_v1.py`)
- Worktree path: `/home/telgenbuescher/projects/hlm-v2-long-best-live-baseline-recovery-wt-20261223` (isolated; production worktree branch unchanged)

## Hash deviations

| Deviation | Resolution |
|-----------|------------|
| `e3e64f03` tree ≠ production disk for 11 modules | **Expected** — production retains R1 supplement bytes; recovery commit restores hybrid |
| `hlm_dashboard_state_events_v1.py` not in `e3e64f03` | Restored from **R1** `f35a099d` (deploy manifest `34c8c1b8…`) |

No unexplained disk drift: **0** `hlm_*` files outside `{e3e64f03,f35a099d}` authority at inventory.

## Exclusions honored

No functional edits · no deploy/restart/re-arm/disarm · no exchange writes · no browser tests · SHORT untouched.