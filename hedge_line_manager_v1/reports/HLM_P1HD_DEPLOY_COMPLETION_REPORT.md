# HLM P1H-D Production Deploy — `5681793e` + overlay hotfix

**Fix tag:** `HLM_P1HD_REAL_PENDING_ENTRY_CHART_DRAG_PASS`  
**Deploy status:** `HLM_P1HD_DEPLOYED_BROWSER_PENDING`  
**Restart:** `systemctl --user restart dashboard.service` @ **2026-12-04** (UTC ~08:08+, double restart for overlay import hotfix)

| | Pre | Post |
|--|-----|------|
| `dashboard.service` MainPID | 2422043 (`60459e73` runtime) | **2426236** |
| Git on disk | `5681793e` | `5681793e` + uncommitted hotfix → **see follow-up commit** |
| `/api/health` | 200 | **200** |
| `:3000` listener = MainPID | yes | **yes** (single) |
| Pool `:3002` | 1629228 | **1629228** |
| Pool lab `:3003` | 2320855 | **2320855** |

## Exchange read-only audit (mainnet, API tail `eIZq`)

| Check | Result |
|--------|--------|
| Open orders (Order + StopOrder) | **0** |
| Long / Short size (DOGEUSDT) | **0 / 0** |
| Executions (`bb600d70` links) | **0** |
| **OrderLinkId** `h:bb600d70:41ac8c3e:g2` (history) | **orderId** `1e61ea1c-d514-4817-ad86-aa8cc2989592` |
| Limit price | **0.0547** |
| Qty / leavesQty | **200 / 0** |
| orderStatus | **Cancelled** (`CancelByUser`) |
| cumExecQty | **0** |

### Widerspruch `fetch_open_orders=0` vs. Browser

- **Kein API-/Account-Mismatch:** gleiche Mainnet-Credentials wie REAL START (Audit `guard.ok`, `actual_exchange_writes: 1`).
- **Open book leer**, weil die g2-Order **terminal storniert** ist — nicht weil die API „blind“ wäre.
- History per `orderLinkId` liefert eindeutig **Cancelled**; beim START-ACK war der Zustand **ambiguous** (Timeout, „absent from open book“).
- Browser kann kurzzeitig noch „offen“ wirken oder die Order war zwischenzeitlich sichtbar, bevor **CancelByUser** (History).

**Deploy-Entscheid:** Exchange-Zustand **eindeutig** (flat, keine offene Order). Session war **inkonsistent** (pending + `EXCHANGE_ACCEPTED`), wurde post-restart per **entry lifecycle reconcile** (history-only, **0 exchange writes**) auf `ENTRY_TERMINAL_CANCELLED` gebracht; `order_id` **1e61ea1c-…** archiviert.

## P1H-D loaded

- `hlm_live_pending_entry_v1.sync_pending_entry_order_binding` — present
- Overlay hotfix: `hlm_live_entry_overlay_v1` import `resolve_live_preview_dir` (deploy blocker in `5681793e` ohne Hotfix: `ImportError preview_root`)

## Post-restart checks (`hlm-dogeusdt-baee881d-live`)

| Check | Result |
|--------|--------|
| `pending_entry_session_active` | **false** (order not open — korrekt) |
| `order_map` | **{}** nach terminal reconcile |
| `long_limit_real` overlay | **none** (keine offene Order — korrekt) |
| `draggable` | n/a (no line) |
| REAL arming ENV | `HLM_LIVE_USER_REAL_ARMED=1`, `HLM_LIVE_REAL_WRITES=1` unchanged |
| `HLM_PRIVATE_READ_ENABLED=1`, `HLM_LIVE_PREVIEW_ENABLED=1` | unchanged |
| `drawings.json` SHA-256 | **e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db** (unchanged) |

**Exchange writes during deploy verification:** **0**

## Browser pending (operator)

- Neuer REAL Limit START nur bei bewusster Absicht; aktuell **keine** offene Entry-Order auf Exchange.
- Nach neuem START: Panel **REAL PENDING ENTRY**, grüne Linie, Drag → ein Amend testen.
- Hart-Refresh nach Restart empfohlen.

## Audit reference

- START g2: `2026-12-04T08:01:01Z`, qty **200**, price **0.0547**, link `h:bb600d70:41ac8c3e:g2`
- Terminal reconcile backup: `.../backups/pre_p1ha_terminal_entry_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261204T080925Z`