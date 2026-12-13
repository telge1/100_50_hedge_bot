# HLM Modular V2 — workspace organization

This document is the binding map for **what belongs in normal V2 development view** vs **what stays on disk but outside that view**. It complements [WORKSPACE_INVENTORY.md](WORKSPACE_INVENTORY.md) and [TARGET_DIRECTORY_TREE.md](TARGET_DIRECTORY_TREE.md).

## How to open the clean workspace

| Field | Value |
|-------|--------|
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| Branch | `feature/hlm-modular-v2-v1` |
| Workspace file | `hlm-modular-v2.code-workspace` (multi-root) |

**Cursor Remote SSH:** open the workspace file by absolute path (File → Open Workspace from File…). The Explorer lists named roots first; historical clutter is under **Historical & unrelated**. Policy files and `requirements.txt` live under **Repo essentials**.

Automated guard: `tests/hlm_v2/test_workspace_layout.py`.

---

## Actual Cursor Explorer organization (configured)

| Explorer root | Filesystem path | Purpose |
|---------------|-----------------|---------|
| HLM V2 · src/hlm | `src/hlm/` | Modular package (Phase 1a+) |
| Dashboard & HLM runtime | `dashboard/` | Flask app, `research_charts/hlm_*.py`, pool modules (frozen path) |
| Tests | `tests/` | V2 architecture tests + repo-level research tests |
| Config | `config/` | Shared config templates + `hlm_modular_v2/` policy |
| Tools | `hedge_line_manager_v1/tools/` | Preflight, recovery, architecture metrics (**not relocated yet**) |
| Docs | `docs/` | Architecture + strategy research docs |
| Reports | `reports/` | V2-facing report index (`reports/hlm_v2/`) |
| HLM recovery checkpoints | `hedge_line_manager_v1/reports/` | Immutable recovery checkpoints |
| Cursor rules | `.cursor/rules/` | Agent and developer policy |
| Legacy runtime · order_engine | `order_engine/` | Shared order payload / canonical OM (imported by HLM runtime) |
| Repo essentials | `.` (filtered) | `AGENTS.md`, `requirements.txt`, workspace file, top-level ops notes |
| Historical & unrelated | `.` (filtered) | Research trees, bot archives, scripts, generated results |

Global **search** excludes large historical trees; **tests and architecture scanners read the real filesystem** (nothing is deleted or moved for Explorer convenience).

---

## Classification — every repository root entry

| Entry | Classification | Notes |
|-------|----------------|-------|
| `src/` | **Active HLM V2 source** | `src/hlm/` is the modular target package |
| `dashboard/` | **Required dashboard & pool dependency** | Authoritative HLM runtime under `research_charts/`; pool modules co-located (frozen) |
| `tests/` | **Relevant tests** | `tests/hlm_v2/` (+ legacy paths under `dashboard/research_charts/tests/`) |
| `config/` | **Runtime configuration** | Example YAML; V2 policy in `config/hlm_modular_v2/` |
| `hedge_line_manager_v1/` | **Required development & deployment tooling** | `tools/`, `reports/recovery_checkpoints/` |
| `docs/` | **Relevant documentation** | `docs/hlm_v2/` architecture; `docs/strategy_research/` historical strategy notes |
| `reports/` | **Verification reports (V2 index)** | Pointers to checkpoints; not a substitute for `hedge_line_manager_v1/reports/` |
| `.cursor/` | **Required development tooling** | Rules for V2 + canonical integration policy |
| `.githooks/` | **Required development tooling** | Local commit guards |
| `order_engine/` | **Required legacy runtime dependency** | Imported by HLM execution and canonical OM bridges |
| `core/` | **Required legacy runtime dependency** | Root-level shared modules (`dashboard/app.py` inserts repo root on `sys.path`) |
| `models/` | **Required legacy runtime dependency** | Order/position models at repo root |
| `research/` | **Unrelated trading project / historical archive** | OB, liquidity, trend research; not part of V2 modular package |
| `results/` | **Generated or temporary artifact** | Backtest and research outputs |
| `live_bots/` | **Unrelated trading project** | Standalone bot deployments |
| `fixed_cycle_hedge_bot/` | **Unrelated trading project** | Legacy hedge cycle bot |
| `ob_microstructure_breakout_bot/` | **Unrelated trading project** | OB breakout bot |
| `legacy_backup/` | **Historical archive** | Cold backups |
| `_archive_removed_from_main_bot/` | **Historical archive** | Quarantined main-bot removals |
| `deploy/` | **Required development or deployment tooling** | Deploy helpers (not used in normal V2 feature work) |
| `scripts/` | **Historical archive / ops scripts** | One-off research and ops runners |
| `run/` | **Generated or temporary artifact** | Run outputs |
| `systemd/` | **Required development or deployment tooling** | Unit/timer samples for collectors |
| `tmp_debug_multi/` | **Generated or temporary artifact** | Debug JSON |
| `AGENTS.md` | **Relevant documentation** | Repo-wide agent policy (includes V2 lineage) |
| `DASHBOARD_RESTART.md` | **Relevant documentation** | Production restart procedure |
| `requirements.txt` | **Required dashboard dependency** | Python deps for dashboard/HLM |
| `hlm-modular-v2.code-workspace` | **Required development tooling** | Multi-root Explorer layout |
| `*.md` (strategy / TODO at root) | **Historical archive / strategy docs** | Pre-V2 notes; migrate into `docs/strategy_research/` over time |
| `analyze_hedge_logs.py`, `ob_bybit_level_charts.py` | **Historical archive** | Standalone scripts |
| `bot_control.sh`, `start_fixed_cycle.sh` | **Unrelated trading project** | Legacy bot control |
| `0`, `short` | **Generated or temporary artifact** | Empty placeholders |
| `(base) telgenbuescher@server-telgenbuesc.yaml` | **Historical archive** | Accidental shell artifact |
| `.pytest_cache/` | **Generated or temporary artifact** | Local test cache |

---

## Actual filesystem tree (summary)

**Repository root (depth 1):**

```
hlm-modular-v2-dev/
├── src/hlm/                 # V2 modular package
├── dashboard/               # Flask + research_charts + pool modules
├── tests/                   # hlm_v2 + research test suites
├── config/                  # shared + hlm_modular_v2/
├── docs/                    # hlm_v2/ + strategy_research/
├── reports/hlm_v2/          # V2 report index
├── hedge_line_manager_v1/   # tools/ + reports/recovery_checkpoints/
├── order_engine/            # legacy shared order layer
├── core/, models/           # legacy shared Python at repo root
├── research/, results/      # historical research (large)
├── live_bots/, fixed_cycle_hedge_bot/, ob_microstructure_breakout_bot/
├── legacy_backup/, _archive_removed_from_main_bot/
├── deploy/, scripts/, run/, systemd/, tmp_debug_multi/
├── AGENTS.md, requirements.txt, hlm-modular-v2.code-workspace, …
└── .cursor/rules/
```

**V2 package (`src/hlm/`, depth 2):** `core/`, `strategy/`, `exchange/`, `execution/`, `positions/`, `accounting/`, `reconciliation/`, `safety/`, `persistence/`, `chart/`, `preview/`, `architecture/` — each with component `README.md` enforced by `tests/hlm_v2/test_package_structure.py`.

**Authoritative HLM runtime (unchanged location):** `dashboard/research_charts/hlm_*.py` (~256 modules) — see [MIGRATION_MAP.md](MIGRATION_MAP.md).

---

## Proposed clean filesystem tree (target end state)

Physical moves happen **only per approved migration phase**; until then Explorer layout + docs provide the clean view.

```
hlm-modular-v2-dev/
├── src/hlm/                          # all extracted modular code
├── dashboard/                        # app shell, static, templates, pool (frozen paths)
│   └── research_charts/              # shrinks as hlm_* modules migrate out
├── tests/
│   ├── hlm_v2/
│   └── integration/                  # (future) consolidated HLM regression entry
├── config/
│   └── hlm_modular_v2/
├── docs/hlm_v2/
├── reports/hlm_v2/
├── tools/                            # future: symlink or move from hedge_line_manager_v1/tools
├── legacy/                           # future: order_engine, root core/models (read-only bridge period)
│   ├── order_engine/
│   └── shared_root/
├── archive/                          # future: research/, results/, old bots (read-only)
├── hedge_line_manager_v1/reports/    # immutable checkpoints (permanent)
├── .cursor/rules/
├── AGENTS.md
├── requirements.txt
└── hlm-modular-v2.code-workspace
```

---

## Required legacy dependencies (do not hide from tests)

| Dependency | Path | Consumed by |
|------------|------|-------------|
| HLM runtime modules | `dashboard/research_charts/hlm_*.py` | Dashboard API, worker, REAL/mock execution |
| State / lifecycle snapshots | `hlm_central_state_snapshot_v1.py`, `hlm_hedge_lifecycle_v1.py` | SM bridges in `src/hlm/core/state_machine/` |
| Trade coordinator | `hlm_trade_coordinator_v1.py` | `src/hlm/core/trading_manager/` |
| Live execution | `hlm_live_real_execution_v1.py` | Exchange writes (future `src/hlm/execution/`) |
| Persistence | `hlm_live_real_store_v1.py`, `hlm_live_preview_sync_v1.py` | Session saves (future `src/hlm/persistence/`, `preview/`) |
| Canonical OM | `hlm_canonical_order_manager_v1.py` | Order identity / REST |
| Worker | `hlm_autonomous_worker_v1.py` | Background tick loop (`dashboard/app.py`) |
| Order engine | `order_engine/` | Payload builders, `CentralOrderOperations`, canonical OM |
| Root `core/`, `models/` | repo root | `dashboard/app.py` import path |
| Pool runtime (frozen) | `dashboard/pool_order_plan_v1/`, `dashboard/ema_pool_trend_flip_v1/`, `research/pool_recovery_*` | Dashboard pool APIs — **no changes in V2 workspace work** |
| Recovery tooling | `hedge_line_manager_v1/tools/hlm_canonical_*`, `hlm_v2_regenerate_architecture_metrics_v1.py` | Guards and metrics |
| Flask app | `dashboard/app.py`, `dashboard/research_charts/api.py` | HTTP surface |

Bridge allowlists are enforced in `src/hlm/architecture/dependencies.py` and `tests/hlm_v2/test_architecture_contracts.py`.

---

## Legacy compatibility structure (incremental, no mass moves)

| Phase | Action | Risk |
|-------|--------|------|
| **Now (1a–1b)** | Multi-root workspace + docs; **zero** `hlm_*.py` moves | None |
| **1b** | Extract calculators into `src/hlm/strategy/**` with legacy re-exports optional | Low if imports duplicated briefly behind bridges |
| **2** | `order_engine` + root `core/`/`models/` under `legacy/shared/` with `sys.path` shim | Medium — requires dashboard path audit |
| **3** | `tools/` at repo root mirrors `hedge_line_manager_v1/tools/` (move or symlink after operator sign-off) | Low for dev; update systemd/deploy docs |
| **4** | `archive/` holds `research/`, `results/`, retired bots; git history preserved | Low; Explorer-only today |
| **5** | Remove bridges per [MIGRATION_MAP.md](MIGRATION_MAP.md) | High — gated on regression + REAL verification |

**Do not** duplicate trading logic in `src/hlm/` while legacy modules remain authoritative.

---

## Safe incremental relocation plan

1. **Workspace-only (this change)** — configure `hlm-modular-v2.code-workspace`; extend `tests/hlm_v2/test_workspace_layout.py`; update docs. No import path changes.
2. **Root markdown consolidation** — move stray `*.md` at repo root into `docs/strategy_research/` in small commits (operator-approved); leave redirects in root only if something external links to old paths.
3. **`tools/` alias** — after approval, add root `tools/` as symlink to `hedge_line_manager_v1/tools/` **or** retarget workspace folder only (current state).
4. **`reports/`** — keep V2 summaries in `reports/hlm_v2/`; never relocate `hedge_line_manager_v1/reports/recovery_checkpoints/`.
5. **Archive directory** — optional future git mv of `research/` + `results/` → `archive/` with a single compat shim commit; not started here.
6. **Migration phases** — follow [MIGRATION_MAP.md](MIGRATION_MAP.md); one functional commit per extraction; run full `tests/hlm_v2/` + targeted `dashboard/research_charts/tests/test_hlm_*`.

---

## Verification (2026-12-13)

| Check | Command / artifact | Expected |
|-------|-------------------|----------|
| V2 architecture tests | `PYTHONPATH=src python3 -m pytest tests/hlm_v2 -q` | All pass |
| Workspace contract | `tests/hlm_v2/test_workspace_layout.py` | All pass |
| Canonical development preflight | `python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"` | **Pass** when branch/worktree match `feature/hlm-modular-v2-v1` @ `hlm-modular-v2-dev` |
| Legacy mutual imports | `test_architecture_contracts.py` | Baseline stable |
| Production / pool / deploy | — | **Not touched** |

Functional reference commit remains `599d08ef` per [LINEAGE.md](LINEAGE.md).