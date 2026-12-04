# HLM P1HF-B — Deployed autonomous observe-only ready

**Status:** `HLM_P1HFB_DEPLOYED_AUTONOMOUS_OBSERVE_ONLY_READY`  
**Recovery tag (impl):** `HLM_P1HFB_AUTONOMOUS_WORKER_AND_WS_FIRST_FILL_DETECTION_PASS` @ `2cb177f1`  
**Entry lifecycle freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd` — **preserved**  
**GL-E2E leak:** `HLM_P1HFB_GL_E2E_BYBIT_TRANSPORT_LEAK_RCA.md` — **cleared (test harness only)**

---

## Deploy train

| Step | Result |
|------|--------|
| GL-E2E RCA + harness fail-closed | Done |
| Regression (GL E2E, create-confirm, GF cancel, P1HF-B unit) | **23/23 PASS** |
| Preflight SHA / listeners / health | `e266d35b…873db` drawings · health **200** · MainPID **2502313** → restart |
| systemd explicit observe-only | `~/.config/systemd/user/dashboard.service.d/hlm-p1hfb-autonomous-observe-only.conf` |
| Canonical restart | `systemctl --user daemon-reload && systemctl --user restart dashboard.service` |

| Production MainPID (post-restart) | **2511164** |
| Health | **200** |
| Drawings SHA (post) | **unchanged** `e266d35b…873db` |
| WS private (status.json) | `connected: true`, `execution.fast.linear: true` |
| Autonomous worker | `running: true`, `observe_only: true` (journal + status file) |
| Credential scope fix | `hlm_worker_ws_v1` → `manual_box_credentials_import_scope()` |

---

## Autonomous worker safety (design + config)

| Requirement | Evidence |
|-------------|----------|
| `HLM_AUTONOMOUS_OBSERVE_ONLY=1` | systemd drop-in + code default `autonomous_observe_only()` |
| No auto hedge/exit/amend/cancel writes | `process_real_worker_tick(..., observe_only=True)` skips deferred/exit exchange paths |
| No alternate write path from worker WS thread | WS enqueues reconcile only; fills matched in-process |
| Personal REAL START/AMEND/CANCEL | Unchanged frozen entry modules (`757911fd` baseline) |
| Single worker singleton | `start_autonomous_worker_background()` gate + shared `MESSAGE_QUEUE` |
| No second browser WS for worker | In-process WS thread inside dashboard MainPID |

---

## Performance / regression

- Worker reconcile interval default **15 s** (`HLM_AUTONOMOUS_RECONCILE_INTERVAL_SEC`) — no full-state poll storm.
- Reconcile uses existing `serialized_setup` — same lock family as personal actions (no new lock type).
- REST reads in worker run **off dashboard asyncio event loop** (background threads).
- Entry lifecycle tests **PASS** post-harness fix (see deploy train).

---

## Preflight (read-only, pre-restart)

| Item | Snapshot |
|------|-----------|
| `drawings.json` SHA256 | `e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db` |
| REAL sessions | `baee881d-live` / `621beba0-live` — `real_session_active: false`, no inflight |
| Symbol guard | `{}` |
| Ports 3001–3003 | Unchanged listeners (separate PIDs) |

Backup dir: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1HFB_DEPLOY_PREFLIGHT_20261204/`

---

## Post-deploy verification

| Check | Result |
|-------|--------|
| `systemctl --user is-active dashboard.service` | **active** |
| Single `:3000` listener PID | **2511164** (matches MainPID) |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` in `/proc/$MAINPID/environ` | **1** |
| `HLM_DEV_MODE` on :3000 | **unset** |
| `hlm_worker/status.json` heartbeat | updating (e.g. `2026-12-04T12:42:58Z`) |
| `order_execution_disabled` | **true** (worker guard) |
| Journal | `HLM autonomous worker started (observe_only=True)` — no credential loop after WS fix |
| Ports 3001/3002/3003 | unchanged (separate processes) |

**Note:** `autonomous_worker_status_snapshot()` from a one-off CLI Python is **not** in-process; use `status.json` or authenticated `GET /api/research/hlm/worker/status` for live truth.

---

## Browser independence

- Worker heartbeat / WS / reconcile persist in **MainPID** without HLM panel open.
- Status file: `dashboard/research_charts/user_data/hlm_worker/status.json` (read-only tail).
- `GET /api/research/hlm/worker/status` requires session auth — operator UI; file/journal used for agent read-only proof.

**Live fill processing** remains **unconfirmed** until authorised personal fill test (per policy — no diagnostic orders).

---

## References

- `HLM_P1HFB_AUTONOMOUS_WORKER_AND_WS_FIRST_FILL_DETECTION_PASS.md`
- `HLM_ENTRY_LIFECYCLE_FREEZE.md`
- `DASHBOARD_RESTART.md`