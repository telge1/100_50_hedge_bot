# HLM_AUTHORITATIVE_LONG_EXIT_FINAL_VALIDATION_CANDIDATE_COMMITTED

**Prior candidate:** `e0c61405` / `232594a5` · GitHub review accepted with findings below addressed  
**Production ref:** `8b932585` · **Branch:** `feature/ema-touch-structure-v2`

## Reviewer findings — confirmed and closed

| Finding | Resolution |
|---------|------------|
| Full-exit threshold used `planned_long_qty` first | `authoritative_entry_long_qty_for_session` — WS entry `cum_exec_qty` → `order_map` → `promoted_long_qty` → cancel-path entry history only; planned qty **not** used as fill substitute |
| WS `position_idx=None` / history `positionIdx=0` treated as long close | Require `positionIdx==1` **or** owned `MAIN_LONG_CLOSE` link; hedge/open tags rejected |
| Entry evidence persisted after WS but flush ran before entry match | Worker + test hook reorder: **entry analyze → long-exit ingest → disk flush** |
| `position_flat_externally` bypass | Removed; same authoritative exit + REST zero gate |
| History double-count / partial WS block | Per-order dedupe; WS partial + history complement; time anchors required (`entry_ms`, `last_exec_time_ms`) |
| Stale generation evidence | `normalize_authoritative_evidence_session` on confirm paths |

## Tests (production-near)

`test_hlm_authoritative_long_exit_final_validation_v1.py` — WS `inject_ws_message_for_tests` → disk → `load_real_session` → `process_p1hfg_tick` (A–G).

`test_hlm_authoritative_long_exit_evidence_v1.py` — unit matrix + actual fill 400 / close 400 via promotion + WS.

## Regression

**274 passed**, 13 deselected (`hlm_run_regression_bundle.sh`).  
Checkpoint: `recovery_checkpoints/HLM_AUTHORITATIVE_LONG_EXIT_FINAL_VALIDATION_COMMIT/`

## Deployment

**NOT approved** — validation candidate only. No deploy, restart, or exchange writes.

## Remote commit

| Field | Value |
|-------|--------|
| Functional SHA | `f5567997` |
| Remote verify | `git ls-remote origin feature/ema-touch-structure-v2` |