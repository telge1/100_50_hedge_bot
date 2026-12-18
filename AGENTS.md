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

**Authority:** [docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md](docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md) · [HLM_README.md](HLM_README.md)

| Role | Path / ref |
|------|------------|
| **Active HLM development branch** | `hlm-v2` |
| **Active HLM source root** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Active Dashboard / chart development branch** | `feature/dashboard-research-charts-v2` |
| **Historical modular worktree (read-only)** | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` · `feature/hlm-modular-v2-v1` |
| **Historical integration worktree (read-only)** | `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev` |
| **Rebuild dev listener (historical)** | `/home/telgenbuescher/projects/spread_hlm_rebuild_dev` (:3001) |

No additional persistent HLM development worktree. Do not synchronize divergent source trees.

Cursor rule: [.cursor/rules/hlm-canonical-development-worktree.mdc](.cursor/rules/hlm-canonical-development-worktree.mdc).

### Mandatory preflight

Before **any** HLM file modification, commit, or deployment preparation:

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"
```

**Exit non-zero → STOP.**

**Immutable functional recovery reference (unchanged):** tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` → `b624027770272e868d131dd722fd29a9e4d2ddb8`.

Binding HLM process protocol: [Master_Prompt.md](src/hlm/Master_Prompt.md) (V5).

### Assignment scope enforcement (mandatory, M6)

HLM development commits (staged paths under functional manifest prefixes / `src/hlm/`) **require** an operator-approved scope file:

- Set `HLM_ASSIGNMENT_SCOPE_FILE` to a v1 scope file (`baseline`, `permit`, optional `require` lines).
- Enforced by `hedge_line_manager_v1/tools/hlm_assignment_scope_staged_v1.py` via `.githooks/pre-commit` (no agent override).
- Blocks: missing/invalid scope, unstaged paths outside `permit`, functional manifest drift vs baseline outside `permit`.
- Hooks detect scope at commit time; they **do not** prevent working-tree edits. Function-level scope remains independent diff review.

### Simplified regression and acceptance (Gate E option B)

- **No** historical regression infrastructure recovery. **No** wrapper regression framework.
- Each assignment lists **explicit regression commands** (focused `pytest` modules, etc.).
- Document any unavailable historical gates (e.g. absent `hlm_v2_mandatory_legacy_regression_gates_v1.sh`, `tests/hlm_v2/` tree) as **waived with operator approval** — do **not** claim full Gate E PASS without evidence.
- **Operator-controlled REAL testing and log analysis** is decisive functional acceptance; automated pytest pass ≠ REAL acceptance.
- Mandatory: component log verification, independent source diff vs approved plan, recovery tag + push + remote verify, **separate** production activation approval.

### Production source protection (canonical root = production root)

Functional source edits require an operator-approved **safe maintenance window**. Disarming alone is insufficient. Before functional changes (operator-executed where applicable): fresh authenticated exchange safety verification; resolved active/unresolved lifecycles; authorized service stop; confirm affected processes stopped; pre-change recovery checkpoint. **Read-only** component verification does not require stopping production. Deferred exchange/session issues remain unresolved.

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