# HLM P1G-B — Deploy preflight (pending entry + symbol guard)

**Base:** `290f0a34` + pending-entry patch  
**Status:** `HLM_P1GB_DEPLOYED_BROWSER_PENDING`

## 1. Pending entry session ownership

| Requirement | Evidence |
|-------------|----------|
| Order-ID after Limit ACK | `execute_start` → `order_map[LIVE_ENTRY_REF]` + `save_real_session` (always, incl. `EXCHANGE_ACCEPTED`) |
| Fill worker / monitoring | `live_real_state` → `reconcile_pending_entry_session` (REST terminal + positions, no hedge writes) while `pending_entry_session_active` |
| Hedge readiness separated | `real_session_active` false until `ORDER_CONFIRMED`; `entry_allows_dependent_orders` + worker hedges only when `real_session_active` |
| Repeat START blocked | `reason` ∈ `pending_entry_session_active`, `entry_order_already_mapped`, `real_session_already_active` |
| Lab / foreign coordination | Session flag `pending_entry_session_active` on disk; Order Lab `preflight.py` blocks on pending **or** active REAL |
| Symbol guard (bots) | `write_guard_symbol` on START; `ensure_symbol_guard_env_defaults()` pins `HLM_SYMBOL_GUARD_PATH` |
| Restart recovery | `order_map` + `entry_submit_status` in `*_real_exec.json`; reopen via `HlmLiveRealSession.open`; poll on `live/real/state` |
| No hedge before fill | `process_real_worker_tick` requires `real_session_active`; pending reconcile does not call `activate_deferred_orders` |

**Tests:** `test_hlm_p1gc_pending_entry_ownership_v1.py` (5 passed)

## 2. Symbol guard writer/reader parity (dashboard)

| Check | Result |
|-------|--------|
| Writer | `write_guard_symbol` after `ensure_symbol_guard_env_defaults()` |
| Reader (dashboard) | `symbol_guard_paths_audit()` / preflight `guard_path` |
| Reader (watchdog) | Same JSON path when `HLM_SYMBOL_GUARD_PATH` or `HLM_LIVE_REAL_EXEC_DATA_DIR` set |

**Ops note (not auto-changed):** live bot watchdog units should use the same guard file:

`…/dashboard/research_charts/user_data/hlm_live_real_exec_v1/hlm_active_live_symbols.json`

(e.g. `HLM_SYMBOL_GUARD_PATH=…` in bot env). Dashboard pins defaults in-process without altering `dashboard.service` Environment block.

## 3. Exchange read-only (pre-restart)

- Tool: `hlm_bybit_readonly_v1.fetch_positions` / `fetch_open_orders` (25s cap)
- Result: `READONLY_OK` — Long **0**, Short **0**, open orders **0**, avg **0**
- **Note:** Differs from your Lab Market ref (Long 400). Treat account/snapshot as authoritative before any REAL START; agent performed **no writes**.

## 4. Deployment

- `systemctl --user restart dashboard.service` (approved)
- SIM Q0=400 / LIVE preview files untouched
- No chart line deletes, no REAL START, no position changes by agent