# HLM automatic Close Rest + native amend — production activation 20261205T1310Z

**Code:** `d4b0de37`  
**Rollback tag:** `stable-hlm-real-execution-lifecycle-20261205` (`1c16683a`)  
**Prior MainPID:** see `files/pre_restart_mainpid.txt`  
**Exchange writes during preflight/deploy:** **0**

## Preflight — PASS

- `files/exchange_readonly_snapshot.json` — DOGEUSDT **0/0**, **0** open orders
- `real_session_active` **false**; `entry_submit_status` **ENTRY_POSITION_FLAT_RECONCILED** (`state_backup/*_real_exec.json`)
- No entry amend/cancel inflight; `execution_fault` null; worker **0** active sessions
- `files/state_backup/` + `files/sha/backup_sha256.json`

## Regression — PASS

- `files/regression_summary.txt` — **190 passed**, 8 deselected (`HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`; Close Rest flags unset for bundle)

## Code confirmation (Close Rest V1)

| Requirement | Evidence |
|-------------|----------|
| Only after confirmed partial TP fill | `hlm_live_close_rest_execution_v1._confirmed_partial_tp_fill`, `hedge_close_25_fill_confirmed` |
| No foreign short close | Session `short_qty` + partial TP first (`short_qty < half` long hedge) |
| No duplicate creates | `close_rest_create_locked`, `CLOSE_REST_*` lifecycle, `order_map.close_rest_auto_v1` |
| Fresh last price + rising trigger | `fetch_live_price_snapshot`, `hedge_trigger_crossed_block`, `DIRECTION_UP` |
| No market fallback if crossed | `CLOSE_REST_TRIGGER_ALREADY_CROSSED`, `actual_exchange_writes: 0` |
| Native amend via central ops | `submit_hedge_conditional_trigger_amend` in `hlm_live_close_rest_native_amend_v1` |
| Manual trigger not overwritten | `close_rest_manual_trigger` skips `initial_close_rest_trigger` recalc |
| UNKNOWN no recreate | `CLOSE_REST_UNKNOWN` not in auto-retry create path; active/submitting blocks |

## Activation

- New drop-in: `systemd_dropins/hlm-close-rest-native-amend.conf` → `HLM_CLOSE_REST_EXECUTION_ENABLED=1`, `HLM_CLOSE_REST_NATIVE_AMEND=1`
- **Preserved:** `HLM_PARTIAL_TP_NATIVE_AMEND=1`, `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg` (re-hedge / combined BE off)
- `systemctl --user daemon-reload` + `restart dashboard.service` per `DASHBOARD_RESTART.md`

## Post-deploy — PASS

- **Post MainPID:** `2826675` (`files/post_restart_mainpid.txt`)
- `/api/health` **200**; `:3000` = MainPID; no extra `app.py`
- **+** `HLM_CLOSE_REST_EXECUTION_ENABLED=1`, `HLM_CLOSE_REST_NATIVE_AMEND=1` (`files/post_restart_hlm_env.txt`)
- Worker online; WS connected + authenticated (`files/hlm_worker_status_post.json`)

**Tag:** `stable-hlm-close-rest-native-amend-deployed-ready-20261205`