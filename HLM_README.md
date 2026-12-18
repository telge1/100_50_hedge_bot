# HLM V2 — project entry (single source)

**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**

---

## Sole active authority

| Field | Value |
|-------|--------|
| **Branch** | `hlm-v2` |
| **Source root** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Process protocol** | [src/hlm/Master_Prompt.md](src/hlm/Master_Prompt.md) |
| **Agent / hook policy** | [AGENTS.md](AGENTS.md) |
| **Navigation** | [docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md](docs/hlm_v2/CANONICAL_SOURCE_AUTHORITY.md) |

No additional persistent HLM development worktree. GitHub default branch unchanged.

---

## Functional baseline (immutable reference)

| Item | Value |
|------|--------|
| Partial REAL verify tag | `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |
| Commit | `b624027770272e868d131dd722fd29a9e4d2ddb8` |
| **1038-path manifest** | [recovery checkpoint manifests](hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/manifests/source_post.sha256) |
| **File modes** | [file_modes.tsv](hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/metadata/file_modes.tsv) |

Productive Python/JS under `dashboard/research_charts/hlm_*`, `src/hlm/`, and listed dashboard assets constitute the **functional HLM inventory**. Other repository paths (pools, research, legacy reports) are **not** implied to be HLM trading authority.

---

## Architecture documentation

| Phase | Documents |
|-------|-----------|
| M0–M1C | [M0](docs/hlm_v2/PHASE_M0_MODULAR_ARCHITECTURE_READINESS_AUDIT_20261218.md) · [M1A](docs/hlm_v2/PHASE_M1A_CENTRAL_ARCHITECTURE_SIMPLIFICATION_ANALYSIS_20261218.md) · [M1B](docs/hlm_v2/PHASE_M1B_DATA_OWNERSHIP_MUTATION_AUTHORITY_ANALYSIS_20261218.md) · [M1C](docs/hlm_v2/PHASE_M1C_LEGACY_DEPENDENCY_COMPLEXITY_REDUCTION_AUDIT_20261218.md) |
| M2 interfaces | [Index](docs/hlm_v2/PHASE_M2_COMPLETE_ARCHITECTURE_ANALYSIS_INDEX_20261218.md) · M2.1–M2.9 under `docs/hlm_v2/PHASE_M2_*` |
| M3 target | [HLM_V2_M3_APPROVED_TARGET_ARCHITECTURE.md](docs/hlm_v2/HLM_V2_M3_APPROVED_TARGET_ARCHITECTURE.md) |
| M4 verification | [HLM_V2_M4_COMPONENT_VERIFICATION_SPECIFICATION.md](docs/hlm_v2/HLM_V2_M4_COMPONENT_VERIFICATION_SPECIFICATION.md) |
| M5 roadmap | [HLM_V2_M5_COMPONENT_DEVELOPMENT_ROADMAP.md](docs/hlm_v2/HLM_V2_M5_COMPONENT_DEVELOPMENT_ROADMAP.md) |

---

## Business logic (BL-01–BL-23)

Normative requirements: [PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md](docs/hlm_v2/PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md)

---

## Component inventory and ownership

Authoritative **runtime** modules: `dashboard/research_charts/hlm_*.py` (legacy integration surface) bridging to **`src/hlm/`** packages (modular target). Ownership and migration intent are defined in M2/M3 docs and M3 architecture §components — prefer package `README.md` files under `src/hlm/**/` where present.

---

## Verification requirements

- **Preflight:** `python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"`  
- **Hooks:** `core.hooksPath = .githooks`  
- **M4 verification spec:** [HLM_V2_M4_COMPONENT_VERIFICATION_SPECIFICATION.md](docs/hlm_v2/HLM_V2_M4_COMPONENT_VERIFICATION_SPECIFICATION.md) (T01–T18, mandatory gates A–J)  
- **Exchange auth:** authenticated flat preflight **not passed** (deferred operational)  
- **Legacy manifest test:** `dashboard/research_charts/tests/test_hlm_canonical_development_enforcement_v1.py` predates `hlm-v2`; organizational tests: `hedge_line_manager_v1/tests/test_hlm_single_source_org_enforcement_v1.py`

---

## Roadmap and status

| Topic | Status |
|-------|--------|
| Single-source Git baseline | `HLM_V2_SINGLE_SOURCE_BASELINE_20261218` |
| Modular package integration | Per M3 — **not** functionally verified end-to-end |
| M5 component roadmap | [HLM_V2_M5_COMPONENT_DEVELOPMENT_ROADMAP.md](docs/hlm_v2/HLM_V2_M5_COMPONENT_DEVELOPMENT_ROADMAP.md) — 12-phase dependency order |
| Functional dev baseline | **1038-path** manifest on `hlm-v2` (single source; `BASELINE_DECISION_REQUIRED` superseded — see M5 preamble) |

---

## Recovery

Runbook: [CHECKPOINT.md](hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/CHECKPOINT.md)

Pre-change tags: `recovery-pre-hlm-v2-single-source-baseline-20261218T153531Z` (HEAD before baseline commits).

---

## Historical (inactive for HLM development)

| Environment | Note |
|-------------|------|
| `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` | `feature/hlm-modular-v2-v1` — preservation |
| `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev` | integration lineage |
| `/home/telgenbuescher/projects/spread_hlm_rebuild_dev` | Rebuild dashboard **:3001** (separate process; not stopped in baseline assignment) |
| `hlm-real-chart-sync-long-exit-cleanup` | Pre-`hlm-v2` production Git branch |

Production dashboard **:3000** (`dashboard.service`) — runtime; restart only per [DASHBOARD_RESTART.md](DASHBOARD_RESTART.md) with operator approval.