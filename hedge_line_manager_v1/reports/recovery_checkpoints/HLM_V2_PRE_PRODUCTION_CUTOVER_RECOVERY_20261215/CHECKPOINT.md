# HLM V2 pre-production cutover — production baseline & recovery (2026-12-15)

**Status:** `HLM_V2_PRE_PRODUCTION_CUTOVER_BASELINE_RECORDED`
**Workstream:** A — Production baseline and recovery documentation (Master Operating Protocol V2)
**Recorded at (UTC):** 2026-12-15
**Purpose:** Immutable operator reference for **what is on production :3000 today** and how to **disarm, rollback, and restore** before or after a V2 cutover attempt.

---

## Executive summary

Production dashboard **:3000** runs from the **runtime worktree** below, on branch `hlm-real-chart-sync-long-exit-cleanup`, with **HEAD** at `4bcf1f15` plus a **documented uncommitted overlay** (patch archived). Exchange was **read-only audited FLAT** (DOGEUSDT long/short 0, open orders 0) at baseline capture. The personally verified functional V1 freeze remains **`0bc51292`** (separate lineage reference; do not retag).

---

## Production runtime identity

| Field | Value |
|-------|--------|
| **Production worktree** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Production branch** | `hlm-real-chart-sync-long-exit-cleanup` |
| **Deployed production commit (Git HEAD)** | `4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6` (`4bcf1f15`) |
| **Origin recovery tag (GitHub)** | `recovery-post-hlm-tg21-lifecycle-accounting-gate-20261212T1355Z` |
| **systemd user unit** | `dashboard.service` |
| **Listener** | `127.0.0.1:3000` (production research dashboard) |
| **MainPID at baseline** | `1243063` |
| **Ports left unchanged by policy** | `3001`, `3002` |

**Restart production :3000 only with:**

```bash
systemctl --user restart dashboard.service
```

Do **not** use ad-hoc `kill` + manual `python app.py` for production (:3000) — incomplete pool/env (see repo root `DASHBOARD_RESTART.md`).

---

## Frozen personally verified V1 functional baseline (reference only)

| Role | Ref |
|------|-----|
| **Commit** | `0bc512921e5fec1934159dabde467fc3e5766864` (`0bc51292`) |
| **Tag** | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` — **never move or overwrite** |
| **Checkpoint** | [HLM_V1_REAL_FUNCTIONAL_BASELINE_20261210/CHECKPOINT.md](../HLM_V1_REAL_FUNCTIONAL_BASELINE_20261210/CHECKPOINT.md) |

Regression and REAL verification history for **personally verified execution** trace to `0bc51292`. The **currently deployed** production tree at baseline is **`4bcf1f15`** on `hlm-real-chart-sync-long-exit-cleanup` (post-baseline integration line). Rollback procedures below restore **`4bcf1f15` + archived overlay**, not the freeze tag, unless operator explicitly authorizes a deeper historical rollback.

---

## Pool runtime baseline (binding — do not alter during cutover docs-only work)

| Role | Ref |
|------|-----|
| **Tag** | `stable-pool-runtime-browser-verified-20261202` |
| **Doc** | [research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md](../../../../research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md) |

---

## Live exchange snapshot (read-only audit at baseline)

| Check | Result |
|-------|--------|
| **Symbol** | DOGEUSDT |
| **Long position** | `0.0` |
| **Short position** | `0.0` |
| **Open orders** | `0` |
| **Overall** | **100% FLAT** (read-only Bybit audit; no writes performed for this checkpoint) |

**Pre-cutover / pre-rollback rule:** Re-verify flat (positions + open orders) immediately before disarm, deploy, or tree restore. Do not proceed with destructive rollback while non-flat unless operator explicitly reconciles live state first.

---

## Uncommitted production overlay (archived)

Production Git HEAD is `4bcf1f15`, but the **live runtime tree** may include **uncommitted** changes relative to that commit. A full patch was archived for byte-level restore.

| Field | Value |
|-------|--------|
| **Patch SHA256** | `1a6a2a2c891a1295aca9a73c3ee01c6029ad4b8f9eb4ae00d625a7dde864926c` |
| **Archive root** | `/home/telgenbuescher/.local/state/cursor/agent-stores/cursor_agent_stores/23a5a049-776e-48fe-aacc-6523b42de2bd/files/production_recovery_snapshot_20261215/` |
| **Patch file** | `production_uncommitted.patch` |
| **Recorded HEAD file** | `production_head.txt` → `4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6` |
| **Recorded branch file** | `production_branch.txt` → `hlm-real-chart-sync-long-exit-cleanup` |
| **systemd drop-in copies** | `systemd_dropins/` (snapshot of `~/.config/systemd/user/dashboard.service.d/` at capture time) |

Verify archive integrity before use:

```bash
sha256sum production_recovery_snapshot_20261215/production_uncommitted.patch
# expect: 1a6a2a2c891a1295aca9a73c3ee01c6029ad4b8f9eb4ae00d625a7dde864926c
```

---

## V2 / systemd note

If a V2 operator trial added **drop-in overrides** under `~/.config/systemd/user/dashboard.service.d/`, rollback must **remove V2-specific drop-ins** (and any experimental unit fragments), then `daemon-reload` before restart. The archived `systemd_dropins/` directory documents the **pre-cutover** production overlay set for diff and selective restore.

---

## Executable rollback procedure (operator)

Execute in order. **Stop** if exchange is not flat unless operator authorizes reconciliation-first recovery.

### 1. Disarm REAL writes (systemd / env — not ad-hoc shell on :3000)

Ensure production unit environment does **not** arm live exchange writes:

- `HLM_LIVE_REAL_WRITES=0`
- `HLM_LIVE_USER_REAL_ARMED=0`

Edit only `~/.config/systemd/user/dashboard.service.d/` drop-ins (see `DASHBOARD_RESTART.md`). Then:

```bash
systemctl --user daemon-reload
```

### 2. Verify exchange flat

Confirm DOGEUSDT (and any armed symbols):

- long = 0, short = 0
- open orders = 0

Use read-only REST or operator-approved audit tooling. **No deploy/rollback** if required regression safety checks depend on flat and this fails.

### 3. Stop production dashboard

```bash
systemctl --user stop dashboard.service
```

Confirm no stray listener on `:3000`:

```bash
pgrep -af 'python app.py' || true
ss -ltnp | grep ':3000' || true
```

### 4. Restore production worktree to baseline `4bcf1f15`

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git fetch origin
git checkout hlm-real-chart-sync-long-exit-cleanup
git checkout 4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6
```

Re-apply the **archived uncommitted overlay** if production depended on it at baseline capture:

```bash
ARCHIVE=/home/telgenbuescher/.local/state/cursor/agent-stores/cursor_agent_stores/23a5a049-776e-48fe-aacc-6523b42de2bd/files/production_recovery_snapshot_20261215
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
sha256sum -c <(echo '1a6a2a2c891a1295aca9a73c3ee01c6029ad4b8f9eb4ae00d625a7dde864926c  production_uncommitted.patch')
git apply "$ARCHIVE/production_uncommitted.patch"
```

If `git apply` conflicts, stop and restore from `ARCHIVE/systemd_dropins/` + manual diff — do not force-push production trees.

### 5. Remove V2 drop-in(s)

Remove any **V2 cutover trial** fragments from:

`~/.config/systemd/user/dashboard.service.d/`

Restore from `ARCHIVE/systemd_dropins/` only if operator intends to match **2026-12-15 baseline** exactly.

### 6. Reload systemd and restart production

```bash
systemctl --user daemon-reload
systemctl --user restart dashboard.service
```

### 7. Post-restart verification (mandatory)

| Check | Command / expectation |
|-------|------------------------|
| Unit active | `systemctl --user is-active dashboard.service` → `active` |
| MainPID | `systemctl --user show dashboard.service -p MainPID --value` |
| Listener :3000 | `ss -ltnp \| grep ':3000'` matches MainPID |
| Health | `curl -fsS http://127.0.0.1:3000/api/health` → HTTP **200**, body includes `"ok": true` |
| Full env | Per `DASHBOARD_RESTART.md` (pool paths, isolation flags) |
| Pools in browser | Pools render; frozen pool baseline unchanged |
| Single :3000 owner | Only one `app.py` (or unit child) owns `:3000` |

---

## Git recovery references

```bash
# Confirm tag on origin
git ls-remote origin refs/tags/recovery-post-hlm-tg21-lifecycle-accounting-gate-20261212T1355Z

# Checkout recorded production commit
git checkout 4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6
```

---

## Canonical development authority (reminder)

| Role | Authorized target |
|------|-------------------|
| HLM integration development | branch `feature/hlm-unified-direction-integration-v1`, worktree `hlm-unified-direction-integration-dev` |
| HLM modular V2 development | branch `feature/hlm-modular-v2-v1`, worktree `hlm-modular-v2-dev` |
| **This production tree** | **Runtime / rollback target only** — not canonical V2 dev unless operator overrides |

---

## Limitations of this checkpoint

- Documents **baseline capture** and **rollback to `4bcf1f15` + archived patch**; does **not** authorize automatic production deploy of V2 candidates.
- Does **not** replace personally verified REAL matrix at `0bc51292`.
- Browser REAL re-verification after rollback is **operator-owned**; mark new verification with a **new unique tag**, never retag the freeze.

---

## Change log

| Date | Action |
|------|--------|
| 2026-12-15 | Initial Workstream A checkpoint — production baseline, archive pointers, rollback runbook |