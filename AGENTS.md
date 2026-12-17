# Agent instructions (spread_recovery_hedge_short_dev)

## Pool runtime baseline (binding)

- **Tag:** `stable-pool-runtime-browser-verified-20261202`
- **Doc:** [research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md](research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md)
- Pool application code at **`5af36a0c`** (HLM P11F); do not alter pool load path / Phase-5S / lifetime-resume modules without an explicit user pool-recovery task.
- Historical tags: `stable-mc-load-p4j` (`eb9a8edb`), pool checkpoint commit `96e9a83f`, P4 docs `14b15f14`.

## Production dashboard (port 3000)

When a task requires restarting the production research dashboard on **port 3000**:

1. **Only** use: `systemctl --user restart dashboard.service` (after `daemon-reload` if unit/drop-ins changed).
2. **Never** use `kill` + `nohup ../.venv/bin/python app.py` with a partial environment for production :3000.
3. After restart, verify: `systemctl --user is-active`, MainPID matches `:3000` listener, `/api/health` → 200, required env vars present (see `DASHBOARD_RESTART.md`), **pools in browser**, no orphan `app.py` holding RAM without owning `:3000`.
4. Do **not** stop or restart listeners on **3001** or **3002** unless the user explicitly asks.
5. HLM runtime flag changes for production: edit `~/.config/systemd/user/dashboard.service.d/` only — not ad-hoc `export` on manual starts.
6. Emergency: `research/pool_recovery_p4/scripts/dashboard_emergency_manual_fallback.sh` (full env; systemd preferred).

Full detail: [DASHBOARD_RESTART.md](DASHBOARD_RESTART.md).

## HLM REAL / exchange writes

Do not set `HLM_LIVE_REAL_WRITES`, `HLM_LIVE_USER_REAL_ARMED`, or mock execution on production :3000 unless the user explicitly arms REAL trading.

## HLM and Dashboard development branches (binding)

**Authority:** [docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md](docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md) (two-branch ownership).

| Role | Path / ref |
|------|------------|
| **Active HLM development branch** | `feature/hlm-modular-v2-v1` |
| **Active HLM development worktree** | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| **Active Dashboard / chart development branch** | `feature/dashboard-research-charts-v2` |
| **Production runtime tree (not for dev)** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Historical preservation (read-only)** | `feature/hlm-unified-direction-integration-v1` @ `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev` |

Cursor rule: [.cursor/rules/hlm-canonical-development-worktree.mdc](.cursor/rules/hlm-canonical-development-worktree.mdc).

Cross-branch merges touching shared paths (`dashboard/research_charts/api.py`, HLM script tags in `research_charts.html`, etc.) require **explicit operator approval**.

### Mandatory preflight

Before **any** HLM file modification, commit, or deployment preparation:

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"
```

**Exit non-zero → STOP.** Do not switch branch, worktree, stash, reset, or clean automatically.

Before byte-deploy or deployment regression on a candidate:

```bash
./hedge_line_manager_v1/tools/hlm_canonical_production_byte_deploy_preflight_v1.sh \
  --candidate-sha <immutable-sha> \
  --authorized-sha <same-sha> \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/<…>/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/<…>/deploy_runtime.sha256
```

Candidate inspection / regression dry-runs: `hlm_canonical_deployment_preflight_v1.py --mode inspect` (authorization optional).

Production runtime Git `HEAD` does **not** have to equal the deployed runtime commit (byte-deploy). Production mode rejects candidates not on the anchored canonical integration **lineage** (baseline `7076c08a`), wrong authorized SHA, missing checkpoint, or inconsistent runtime manifest — **except** narrowly scoped **V2 client byte-deploy** (see below).

**V2 client byte-deploy** (DISARMED chart-only; `feature/hlm-modular-v2-v1` worktree): use the same `hlm_canonical_deployment_preflight_v1.py` with `--v2-client-byte-deploy`, mandatory `--deploy-verify-phase pre|post`, operator **production approval JSON** (`--production-approval-file`), manifest limited to `dashboard/static/js/research/hlm_hedge_manager_v1.js`, `dashboard/static/js/research/research_charts.js`, and `dashboard/templates/research_charts.html`. JS bytes must match immutable candidate Git objects and staged artifacts; HTML must be production-derived with exactly two approved cache-token line changes. Pre phase verifies candidate/staged/manifest and DISARMED operational gates (exchange flat, no REAL/pending entry, REAL writes/arming disabled, worker WS health; sticky `last_execution_fault` alone does not block this scope). Post phase verifies production filesystem hashes, archived production template provenance, and HTTP-served JS/HTML tokens (`--served-base-url`). Integration lineage rules unchanged for all other manifest scopes. `HLM_CANONICAL_DEVELOPMENT_OVERRIDE` does **not** excuse a blocked production preflight.

### Local commit protection

```bash
./hedge_line_manager_v1/tools/hlm_install_local_git_hooks_v1.sh
```

HLM-staged commits are allowed only on `feature/hlm-modular-v2-v1` @ `hlm-modular-v2-dev` (see staged path prefixes in `.githooks/README.md`). `HLM_CANONICAL_DEVELOPMENT_OVERRIDE`, `HLM_CANONICAL_OVERRIDE_REASON`, inline or exported overrides, and `--no-verify` require **separate explicit operator authorization** for each use (`src/hlm/Master_Prompt.md` §6). If either override variable is set without authorization, **STOP**. See [.githooks/README.md](.githooks/README.md) for mechanism and limits (local-only hooks).

Binding HLM process protocol: operator-approved [Master_Prompt.md](src/hlm/Master_Prompt.md) in the canonical worktree (read the file header for the current version).

Divergent historical branches (e.g. `hlm-real-chart-sync-long-exit-cleanup`) are for **read-only** inspection unless the operator explicitly authorizes development there.

## HLM stability, git backup, and regression protection (mandatory)

Stability and recoverability take priority over new HLM features. Cursor rule: [.cursor/rules/hlm-stability-and-recovery.mdc](.cursor/rules/hlm-stability-and-recovery.mdc).

### Before every implementation

- Inspect `git status`; record HEAD, branch, remote, **deployed revision**, and **last personally verified functional baseline**.
- Ensure existing relevant commits are on the **authorized remote** (`origin` — private `telge1/100_50_hedge_bot`; never push trading code to an unverified or public remote).
- Create a **uniquely named pre-change recovery tag**; **push** the tag; verify with `git ls-remote origin refs/tags/<tag>` (local-only is not backup).
- If remote push fails, report and **do not** proceed with another production deployment.
- Never commit or push credentials, API keys, tokens, environment secrets, or sensitive runtime archives.

### After every correction

- Run **focused** tests for the change and dependent functionality.
- **One functional commit** per correction (no unrelated bundling); push; verify remote commit SHA.
- Document exact changes and **rollback baseline** (checkpoint under `hedge_line_manager_v1/reports/recovery_checkpoints/` or `research/hlm_real/` as appropriate).
- No force-push; no rewriting verified history; do not silently overwrite existing recovery tags.

### Before every deployment (explicit operator authorization only)

- Create and push a unique **deployment recovery tag**.
- Record: deployed commit, candidate commit, functional diff, validation results, personally verified functions, limitations, recovery procedure, relevant frontend cache versions.
- Verify exchange flat and prior execution intents resolved; **no deploy** if required regression checks fail.

### Personally verified checkpoints

When the operator confirms browser or REAL execution: record deployed commit, specific verified functions, unique verification tag/checkpoint, commit documentation, push commit and tag. Do **not** label untested functionality as personally verified or globally stable from unit tests alone.

### Protected HLM functionality (preserve on every change)

REAL START independence; automatic clean start; **worker trade-generation synchronization**; unique logical order identities; current-generation execution accounting; central REST position reconciliation; Long/Short Entry overlays; Initial Long TP; Hedge Open; Partial TP; Re-Hedge; Signed Close Rest; combined BE; dynamic Long TP and Short SL; confirmed exit overlays; independent native amendments; manual override persistence; full-trade closure; RESET SETUP lifecycle; price-scale drag protection; **frozen pool runtime** (tag `stable-pool-runtime-browser-verified-20261202`).

### Regression handling

Stop feature work; identify regression commit; compare to successful execution evidence; fix **demonstrated root cause** only; revalidate the full affected execution chain. No automatic destructive production rollback—reconcile live positions, orders, and pending outcomes first.

### Current production baselines (2026-12-10 audit)

| Role | Ref |
|------|-----|
| **Personally verified REAL functional baseline (frozen)** | Tag `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → **`0bc51292`** — [HLM_V1_REAL_FUNCTIONAL_BASELINE_20261210/CHECKPOINT.md](hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_REAL_FUNCTIONAL_BASELINE_20261210/CHECKPOINT.md) |
| Deployed production dashboard | `0bc51292` (MainPID `275824` at personal verify) |
| Pool runtime freeze | `stable-pool-runtime-browser-verified-20261202` → `research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md` |
| Clean-start multi-regression RCA | `research/hlm_real/HLM_REAL_POST_CLEAN_START_MULTIPLE_REGRESSION_ROOT_CAUSE_20261210.md` |
| Pre–worker-gen-fix recovery tag | `recovery-pre-hlm-clean-start-worker-gen-sync-20261210T1905Z` → `d8bd80c5` |
| Full backend lifecycle verified (mock) | `recovery-hlm-clean-start-worker-gen-full-backend-lifecycle-verified-20261210T2015Z` → `0bc51292` |

### Protected personally verified baseline (mandatory)

The operator personally verified REAL execution on **2026-12-10** (~19:27 UTC), trade_generation **15**, at commit **`0bc51292`**. Tag **`HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210`** must **never** be moved or overwritten.

- **Stop unrelated changes** to personally verified execution functions (see matrix in baseline checkpoint).
- **No architectural redesign** or speculative optimization against this baseline.
- **One isolated functional commit** per future correction; regression-validate against baseline tests + affected REAL chain.
- **Experimental work** stays separate until independently verified.
- Documentation may advance on `HEAD`; the frozen tag stays on **`0bc51292`**.

## HLM Modular Trading Architecture V2 (operator-authorized lineage)

**Single entry (navigation, checkpoint, verification, workflow):** [docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md](docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md)

| Role | Path / ref |
|------|------------|
| **V2 development branch** | `feature/hlm-modular-v2-v1` |
| **V2 development worktree** | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| **Consolidated source checkpoint (fixed)** | `5f932daadff68e86fe0cdda6eb90f54c8cd758f7` (merge; foundation `28cb6961`) |
| **Functional status** | `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — not functionally verified |
| **Calculator / parity reference** | `599d08ef8f1f3ced73caf3e1bbf532481d50c840` |
| **Workspace** | `hlm-modular-v2.code-workspace` (absolute path to V2 worktree) |

Evolving development tip is **`git rev-parse HEAD`** on the V2 branch (advances after each approved commit); do not treat `5f932daa` as permanent current HEAD.

V2 modular work is **not** developed on `feature/hlm-unified-direction-integration-v1` unless explicitly merged by the operator. Use the **V2 worktree** for all post-consolidation HLM V2 changes.

**Development preflight** (`hlm_canonical_development_preflight_v1.py dev`) must **PASS** on the HLM worktree + branch before HLM edits — see [docs/hlm_v2/GIT_WORKFLOW.md](docs/hlm_v2/GIT_WORKFLOW.md). The integration branch is **historical preservation only**.

Before V2 commits touching `dashboard/research_charts/hlm_*`: ensure changes are limited to approved migration phases; run `tests/hlm_v2/` and documented legacy regressions.

AST architecture enforcement (Phase 1e.2+): `hlm.architecture.import_graph.validate_src_hlm_package` and `tests/hlm_v2/test_architecture_import_graph.py` must pass; documented legacy bridge allowlists in `hlm.architecture.policy.LEGACY_BRIDGE_EXCEPTIONS`.

Physical package layout is mandatory: see `src/hlm/**/README.md`, `docs/hlm_v2/TARGET_DIRECTORY_TREE.md`, and `tests/hlm_v2/test_package_structure.py`.

Regenerate legacy architecture metrics (59d08ef runtime modules only):

```bash
python3 hedge_line_manager_v1/tools/hlm_v2_regenerate_architecture_metrics_v1.py
```

Cursor: `.cursor/rules/hlm-modular-v2-architecture.mdc`, `.cursor/rules/hlm-v2-code-hygiene.mdc`.

### V2 code hygiene and legacy retirement (binding)

- **Policy:** [docs/hlm_v2/CODE_HYGIENE.md](docs/hlm_v2/CODE_HYGIENE.md), [docs/hlm_v2/LEGACY_RETIREMENT_POLICY.md](docs/hlm_v2/LEGACY_RETIREMENT_POLICY.md)
- **Inventory:** [docs/hlm_v2/LEGACY_RETIREMENT_INVENTORY.md](docs/hlm_v2/LEGACY_RETIREMENT_INVENTORY.md) — update when adding bridges or retiring legacy paths
- One authoritative implementation per trading function; compatibility wrappers must have retirement criteria; no permanent duplicate legacy + modular bodies
- Static hygiene findings are investigation-only until callers, routes, workers, and deployment scripts are verified
- Legacy removal is incremental per approved migration phases—do not delete runtime `hlm_*.py`, pool modules, recovery archives, or tests without explicit operator authorization

### V2 observability (binding)

- **Policy:** [docs/hlm_v2/OBSERVABILITY.md](docs/hlm_v2/OBSERVABILITY.md)
- **Known legacy test baseline:** [docs/hlm_v2/KNOWN_LEGACY_REGRESSION_BASELINE.md](docs/hlm_v2/KNOWN_LEGACY_REGRESSION_BASELINE.md) (8 pre-existing failures; do not regress calculators)
- Package: `src/hlm/observability/` — structured component logs; `HLM_OBSERVABILITY_LOG_ROOT` for generated files (never commit logs)
- Canonical execution audit remains `hlm_execution_trace_v1` / `HLM_EXECUTION_TRACE_MODE` — no duplicate trace pipeline
- Pure strategy calculators stay I/O-free; integrate logging at component boundaries during migration
- Cursor: `.cursor/rules/hlm-v2-observability.mdc`