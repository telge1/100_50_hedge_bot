# Browser verification — candidate `fac2d8ab` (2026-12-20)

## Protocol

**Global Master Development Protocol V1.0.2** · **HLM Master Operating Protocol V5** · **CONTROLLED**  
Candidate: **`fac2d8ab09c1d54aef54e8c658c21c5b4f381c1e`** · No production · No REAL orders (ColsFakeOM mock).

Prior report for `77205877` remains preserved: [`BROWSER_VERIFICATION_REPORT.md`](BROWSER_VERIFICATION_REPORT.md), [`BROWSER_VERIFICATION_EVIDENCE.json`](BROWSER_VERIFICATION_EVIDENCE.json).

## Verdict: **PASS** (isolated DEV browser harness)

Three consecutive pointer-amendment series per line executed via existing **`hedge_line_manager_v1/tools/tg26_browser_drag_qa.mjs`** (operator-workflow shell, chart pointer simulators, `parent-handle-drawing-event` / exit overlay routing, mock `trading_stop` writes).

Evidence: [`BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_tg26_qa.json`](BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_tg26_qa.json)

| Line | 3× consecutive drags | Mock exchange (`trading_stop` delta) |
|------|----------------------|--------------------------------------|
| Initial LONG TP | **PASS** (`accepted_drags: 3`) | ≥ 1 |
| BE LONG TP | **PASS** | 3 |
| BE SHORT SL | **PASS** | 3 |

`real_exit_drag.ok` and leg ownership validated on final BE drags (tool asserts).

## Environment correction (no application code changes)

| Mechanism | Setting |
|-----------|---------|
| **`HLM_DEV_USER_DATA_DIR`** | Set automatically by COLS harness `--root <tmpdir>` → `_configure_env()` → `ud/` under isolation root (drawings/settings isolated from production `user_data`) |
| **`HLM_LIVE_PREVIEW_DATA_DIR` / exec dirs** | Same `_configure_env` tree under `--root` |
| **`HLM_DEV_POOLS_ROOT`** | `/home/telgenbuescher/projects/orders_hlm_dev` |
| **`HLM_E2E_PYTHON`** | `dashboard/.venv_test/bin/python3` |
| **`HLM_LIVE_READINESS_MOCK`** | `1` (harness default via `_configure_env`) |

### Root cause of prior **BLOCKED** run (`77205877` evidence)

Shell had **`HLM_V2_BYBIT_REST_PORT=1`**, which routes `live_prepare` → V2 REST snapshot → `ColsFakeOM.fetch_positions_direct` shape mismatch (`'str' object has no attribute 'get'` during seed).  

**Fix:** `unset HLM_V2_BYBIT_REST_PORT` in the harness child process (legacy readonly bundle + caught read errors). Wrapper: [`run_isolated_browser_verification_env.sh`](run_isolated_browser_verification_env.sh).

## Reproduce

```bash
/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG28_B2_BE_EXIT_DRAG_SESSION_MUTATE_20261220/run_isolated_browser_verification_env.sh tg26_browser_drag_qa.mjs
```

Optional integrated gate (same env):

```bash
.../run_isolated_browser_verification_env.sh tg26_integrated_browser_e2e.mjs
```

## Scope notes

- **Worker activity:** Normal preview revision / status polling during drags (no worker suspension, no manual flush/prepare endpoints between amendments).
- **Per-drag field matrix** (session `exit_legs`, chart price vs mock TP/SL, order identity): covered at tool level for exchange writes and handler success; extended step capture in `tg28_b2_browser_verification.mjs` requires running from `hedge_line_manager_v1/tools` (Playwright module resolution).
- **No production deployment.**

**STOP**