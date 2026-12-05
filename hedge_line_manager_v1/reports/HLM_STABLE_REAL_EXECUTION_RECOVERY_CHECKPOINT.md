# HLM — stable REAL execution lifecycle recovery checkpoint

**Status:** `HLM_STABLE_REAL_EXECUTION_RECOVERY_CHECKPOINT_VERIFIED`  
**Date (UTC):** 2026-12-05  
**Recovery tag:** `stable-hlm-real-execution-lifecycle-20261205` → git commit **`535e6a98`** (docs + runtime bundle only; application code identical to audit HEAD **`6bb31954`**)  
**Application deploy fix:** `1929e31f` · **Audit report commit:** `6bb31954`

**Production runtime at freeze (no restart during checkpoint):**

| Item | Value |
|------|--------|
| MainPID | **2813828** |
| Unit | `dashboard.service` (user systemd, port **3000**) |
| Working tree | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Branch | `feature/ema-touch-structure-v2` |

**Baseline commit chain (documented milestones):**

| SHA | Role |
|-----|------|
| `1929e31f` | Drawing ownership release after flat reconcile persist order |
| `43f2a238` | Drawing ownership persistence lifecycle deploy documentation |
| `6bb31954` | Complete REAL cycle partial-TP amend **read-only audit** |

**Related production tags (history, not superseded arbitrarily):**

- `stable-hlm-drawing-ownership-persistence-lifecycle-deployed-ready-20261205`
- `stable-hlm-partial-tp-native-amend-activated-ready-20261205`
- `stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205`
- `stable-hlm-trading-panel-realtime-browser-verified-20261205`

**Local runtime bundle (no secrets in git):**  
`recovery_checkpoints/HLM_STABLE_REAL_EXECUTION_RECOVERY_20261205T1250Z/`

---

## 1. Frozen capability matrix (REAL-verified vs not)

Only items with **personal REAL** and/or **production audit** evidence are marked REAL-verified. Lab-only or flag-on-but-not-exercised paths are **not** promoted.

| Capability | REAL-verified | Evidence |
|------------|---------------|----------|
| Trading box (HLM panel) | **YES** | UI freeze + personal cycles |
| Realtime drag price display | **YES** | `HLM_REALTIME_DRAG_PRICE_DISPLAY_DEPLOYED_READY.md` |
| Automatic LIVE synchronisation | **YES** | `HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_DEPLOYED_READY.md` |
| Long limit create + amend | **YES** | GI/GL/G entry path + cycle g25 audit |
| Auto hedge stop market 50% | **YES** | `HLM_FIRST_COMPLETE_REAL_HEDGE_EXECUTION_CYCLE_AUDIT.md` + g25 |
| Native hedge stop `triggerPrice` amend | **YES** | `HLM_HEDGE_STOP_NATIVE_AMEND=1` + g25 (2 amends) |
| Hedge fill | **YES** | g25 session `HEDGE_FILLED` |
| Auto partial TP 25% create | **YES** | g25 `TP_ACTIVE`, order `4265d503-…` @ 0.04266 qty 100 |
| Flat reconcile | **YES** | `ENTRY_POSITION_FLAT_RECONCILED` @ 12:40:30Z |
| Drawing ownership release (open hedge line) | **YES** | `1929e31f` + deploy/audit reports |
| Hedge create latency (exchange fill→create) | **YES** | **5823 ms** this cycle (baseline **6948 ms**) |
| Partial TP native amend (`HLM_PARTIAL_TP_NATIVE_AMEND`) | **Lab YES · HLM personal NO** | OEL REAL PASS; flag **ON** on :3000; **no** `/v5/order/amend` on partial TP in g25 audit |
| Long full TP (e.g. 0.04406) via HLM | **NO** | **NOT_OBSERVABLE** — treat as manual/external unless bot audit appears |
| Close-rest REAL execution | **NO** | Not armed (`HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`) |
| Re-hedge REAL execution | **NO** | Out of `initial_p1hfg` scope |
| Combined BE execution | **NO** | Hypothetical/plan only in preview; no production arm |

**Flag preserved:** `HLM_PARTIAL_TP_NATIVE_AMEND=1` (drop-in `hlm-partial-tp-native-amend.conf`).

---

## 2. Git recovery

### 2.1 Checkout frozen code

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git fetch origin tag stable-hlm-real-execution-lifecycle-20261205
git checkout stable-hlm-real-execution-lifecycle-20261205
# or: git checkout 6bb31954
```

Pools application code freeze (relative to dashboard baseline): see `DASHBOARD_RESTART.md` — pool load path frozen at **`5af36a0c`** on `pools+ob+delta_bot` unless user requests pool-recovery work.

### 2.2 Verify remote

```bash
git ls-remote origin refs/tags/stable-hlm-real-execution-lifecycle-20261205
git rev-parse stable-hlm-real-execution-lifecycle-20261205
# expect tag: 535e6a98… (checkpoint doc); app code at 6bb31954 / fix 1929e31f
```

---

## 3. Runtime flags (effective on MainPID 2813828)

Sanitised full list: `recovery_checkpoints/HLM_STABLE_REAL_EXECUTION_RECOVERY_20261205T1250Z/runtime_env_sanitized.txt`

### 3.1 HLM (material)

| Variable | Value | Drop-in / source |
|----------|--------|------------------|
| `HLM_LIVE_PREVIEW_ENABLED` | `1` | `hlm-live-p7-production.conf` |
| `HLM_LIVE_V1_POLICY` | `1` | same |
| `HLM_PRIVATE_READ_ENABLED` | `1` | same (value redacted in bundle) |
| `HLM_LIVE_REAL_WRITES` | `1` | `hlm-live-p12-real-ready.conf` |
| `HLM_LIVE_USER_REAL_ARMED` | `1` | same |
| `HLM_SIM_ENABLED` | `1` | `dashboard.service` unit |
| `HLM_CANONICAL_POOLS_ROOT` | `/home/telgenbuescher/projects/orders_hlm_dev` | unit |
| `HLM_SIM_USER_DATA_DIR` | `…/dashboard/research_charts/user_data/hlm_sim_prod_v1` | unit |
| `HLM_AUTONOMOUS_WORKER_ENABLED` | `1` | `hlm-p1hfb-autonomous-observe-only.conf` |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | `0` | overridden by `hlm-p1hfl-real-initial-hedge-execution.conf` |
| `HLM_HEDGE_EXECUTION_ENABLED` | `1` | `hlm-p1hfl-real-initial-hedge-execution.conf` |
| `HLM_HEDGE_EXECUTION_SCOPE` | `initial_p1hfg` | same (**initial hedge + partial TP only**) |
| `HLM_HEDGE_STOP_NATIVE_AMEND` | `1` | `hlm-cols-v1-native-hedge-amend.conf` |
| `HLM_PARTIAL_TP_NATIVE_AMEND` | `1` | `hlm-partial-tp-native-amend.conf` |

**Must remain unset on production :3000** (per `DASHBOARD_RESTART.md` template): `HLM_DEV_MODE`, `HLM_LIVE_MOCK_EXECUTION`.  
Note: REAL arm flags above are intentionally set via P12 drop-in for this lifecycle.

### 3.2 Pool / research (unchanged baseline)

| Variable | Value |
|----------|--------|
| `POOLS_OB_DELTA_BOT_ROOT` | `/home/telgenbuescher/projects/pools+ob+delta_bot` |
| `HISTORICAL_LMV2_BATCH_READER` | `1` |
| `PHASE5S_COMPACT_BATCH_LOADER` | `1` |
| `PHASE5S_MEMBER_PREFILL_REUSE_ENABLED` | `1` |
| `PHASE5S_MEMBER_PREFILL_LOW_COPY_ENABLED` | `1` |
| `PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP` | `1` |
| `RESEARCH_PANE_GZIP_ENABLED` | `1` |
| `OB_V3_ON_DEMAND_ENABLE` | `true` |

Drop-in copies: `…/HLM_STABLE_REAL_EXECUTION_RECOVERY_20261205T1250Z/systemd_dropins/`

---

## 4. Systemd and restart

**Canonical restart** (`DASHBOARD_RESTART.md`):

```bash
systemctl --user restart dashboard.service
```

After editing unit or drop-ins under `~/.config/systemd/user/dashboard.service.d/`:

```bash
systemctl --user daemon-reload
systemctl --user restart dashboard.service
```

**Service layout:**

- `FragmentPath`: `~/.config/systemd/user/dashboard.service`
- `WorkingDirectory`: `…/spread_recovery_hedge_short_dev/dashboard`
- `ExecStart`: `…/.venv/bin/python app.py`
- `Restart=on-failure`, `RestartSec=5`
- Sibling dev dashboards: **3001 / 3002 / 3003** — do not restart when fixing :3000 only

---

## 5. UI cache busters (browser hard-refresh after code rollback)

| Asset | Query `v=` |
|-------|------------|
| `research_charts.js` | `hlm-realtime-drag-price-display-v1` |
| `hlm_hedge_manager_v1.js` | `hlm-realtime-drag-price-display-v1` |
| iframe `chart.js` | `hlm-realtime-drag-price-display-v1` |
| `pane.html` (`ASSET_V`) | `research-hlm-p5b-ctx-v1` |

---

## 6. Order engine

| Constant | Value | Source |
|----------|--------|--------|
| `ORDER_ENGINE_CHECKPOINT` | `e5640527` | `dashboard/research_charts/hlm_central_order_engine_v1.py` |
| `LAB_ORDER_CHECKPOINT` | `08db317` | same |
| Canonical facade | `CentralOrderOperations` / `order_engine/operations_v1.py` | repo `spread_recovery_hedge_short_dev` |

---

## 7. Worker and private WS

**Status file:** `dashboard/research_charts/user_data/hlm_worker/status.json`  
Snapshot at freeze: `…/hlm_worker_status_snapshot.json`

At checkpoint capture:

- Worker **online**; autonomous worker **running** (`observe_only: false`)
- Private WS **connected + authenticated**; subscriptions incl. `execution.fast.linear`, `order.linear`, `position.linear`
- Setup `hlm-dogeusdt-baee881d-live`: `execution_fault: null`, `hlm_execution_status: OK`
- `last_reconcile_at`: **2026-12-05T12:40:31Z** (post g25 flat)

---

## 8. Drawing and session state (fingerprints only)

SHA256 at freeze (`state_sha256.txt`):

| Path | SHA256 |
|------|--------|
| spread `user_data/drawings.json` | `79b820fc0b6da20b68709f1468ac71403da092c7bc2bdfaff6ab99e976df6cd4` |
| pools `user_data/drawings.json` | `57343fc36145d40ab9b983867a440ad3989c781d38583176b2367ec96fdcb170` |
| spread `indicator_settings.json` | `1705c30ff61d0053ebd61ad7f9bf770d3fb59f9c7ebf95b8424cbe3668fafabc` |
| pools `indicator_settings.json` | `065f4788944ad08b639bb0230bf5393fe77d2e82846dc2e6ec3d6db3b42123f5` |

**Historical session / audit backups** (g25 cycle, pre-flat):  
`recovery_checkpoints/HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT_20261205T1245Z/`

### Restore policy (mandatory)

1. **Never** copy old `*_real_exec.json`, `*_preview.json`, or audit JSONL over production `user_data` while exchange positions/orders differ without operator reconciliation.
2. Roll back **code** via git tag; roll back **disk session** only after flat exchange preflight and explicit personal approval.
3. After ownership fix `1929e31f`, flat reconcile must **persist terminal session** before releasing REAL drawings to `HLM_SIM`.

---

## 9. Preflight and health (post-restart or post-checkout)

```bash
systemctl --user is-active dashboard.service
MAINPID=$(systemctl --user show dashboard.service -p MainPID --value)
ss -ltnp | rg ':3000'
curl -sS -o /dev/null -w 'health=%{http_code}\n' http://127.0.0.1:3000/api/health
```

Confirm:

- Listener PID equals `MainPID`
- `HLM_PARTIAL_TP_NATIVE_AMEND=1` and `HLM_HEDGE_STOP_NATIVE_AMEND=1` in `/proc/$MAINPID/environ`
- `pgrep -af 'python app.py'` shows **one** process bound to **:3000**
- Browser: pools/indicators load (operator spot-check per `DASHBOARD_RESTART.md`)
- HLM: `user_data/hlm_worker/status.json` → WS connected, no `execution_fault`

Optional read-only exchange preflight before REAL arm: flat 0/0, zero open orders, `entry_submit_status` reconciled.

---

## 10. Key reports (read-only audit trail)

| Report | Status token |
|--------|----------------|
| `HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT.md` | `HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT_COMPLETE` |
| `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_DEPLOYED_READY.md` | `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_DEPLOYED_READY` |
| `HLM_PARTIAL_TP_NATIVE_AMEND_ACTIVATED_READY.md` | `HLM_PARTIAL_TP_NATIVE_AMEND_ACTIVATED_READY` |
| `DASHBOARD_RESTART.md` | Pool + dashboard restart binding |

---

## 11. Rollback (code only)

```bash
git checkout stable-hlm-real-execution-lifecycle-20261205
systemctl --user restart dashboard.service
# verify section 9; hard-refresh browser cache busters
```

For **earlier** hedge-only baseline without ownership fix:

```bash
git checkout stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205
```

Use only with reconciliation plan — older builds lack `1929e31f` ownership persist ordering.

---

## 12. Checkpoint verification log

| Step | Result |
|------|--------|
| Application HEAD `6bb31954` on production disk at capture | **PASS** |
| Branch pushed `535e6a98` (checkpoint-only commit) | **PASS** |
| Tag `stable-hlm-real-execution-lifecycle-20261205` → `535e6a98` on `origin` | **PASS** |
| Runtime bundle written (no API secrets) | **PASS** |
| No restart / no exchange writes during checkpoint | **PASS** |

**End status:** `HLM_STABLE_REAL_EXECUTION_RECOVERY_CHECKPOINT_VERIFIED`