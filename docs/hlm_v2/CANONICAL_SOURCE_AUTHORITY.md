# HLM V2 — canonical source authority (single root)

**Status:** `HLM_V2_SINGLE_SOURCE_BASELINE_20261218`  
**Supersedes:** two-worktree organization (`feature/hlm-modular-v2-v1` @ `hlm-modular-v2-dev` as *active* dev) — **historical read-only** after 2026-12-18.

---

## 1. Canonical identity

| Field | Value |
|-------|--------|
| Repository | `telge1/100_50_hedge_bot` (private `origin`) |
| **Active branch** | `hlm-v2` |
| **Active source root** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Central entry | [HLM_README.md](../../HLM_README.md) |

**Evolving tip:** `git rev-parse HEAD` on `hlm-v2`.  
**Do not change** the GitHub default branch as part of this organization.

---

## 2. Immutable functional recovery reference (unchanged)

| Field | Value |
|-------|--------|
| Recovery commit | `b624027770272e868d131dd722fd29a9e4d2ddb8` |
| Recovery tag | `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |
| Functional manifest | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/manifests/source_post.sha256` (1038 paths) |
| File modes | `…/metadata/file_modes.tsv` |

Single-source Git normalization **records** these bytes in `hlm-v2`; it does **not** replace or retag this recovery reference.

---

## 3. Historical environments (inactive for development)

| Role | Path / ref |
|------|------------|
| Modular worktree | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` · `feature/hlm-modular-v2-v1` |
| Integration worktree | `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev` · `feature/hlm-unified-direction-integration-v1` |
| Rebuild dashboard | `/home/telgenbuescher/projects/spread_hlm_rebuild_dev` (:3001) |
| Pre-baseline Git branch | `hlm-real-chart-sync-long-exit-cleanup` |

Preserve branches, tags, directories, and data. Do not synchronize divergent trees.

---

## 4. Planning documentation (preserved on `hlm-v2`)

| Phase | Document(s) | Source commit |
|-------|-------------|---------------|
| M0–M1C | `PHASE_M0_*` … `PHASE_M1C_*` | `524a489c` |
| M2.1–M2.9 | `PHASE_M2_*` + index | `e41928ac` |
| M3 architecture | `HLM_V2_M3_APPROVED_TARGET_ARCHITECTURE.md` | `6fc93e47` |
| M3.1 BL-01–BL-23 | `PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md` | `218c0187` |
| M4 verification spec | [HLM_V2_M4_COMPONENT_VERIFICATION_SPECIFICATION.md](HLM_V2_M4_COMPONENT_VERIFICATION_SPECIFICATION.md) |
| M5 development roadmap | [HLM_V2_M5_COMPONENT_DEVELOPMENT_ROADMAP.md](HLM_V2_M5_COMPONENT_DEVELOPMENT_ROADMAP.md) |

**Functional development baseline (2026-12-18):** normalized **1038-path** inventory on `hlm-v2` @ canonical root (`HLM_V2_SINGLE_SOURCE_BASELINE_20261218`). Historical `BASELINE_DECISION_REQUIRED` (two-tree DEV alignment) is **superseded** — see M4/M5 authority preambles. Immutable recovery reference `b6240277` unchanged.

---

## 5. Enforcement

Development preflight: `hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py` (`dev` / `staged`).  
Deploy preflight lineage: `refs/heads/hlm-v2` with anchor tag `HLM_V2_SINGLE_SOURCE_BASELINE_20261218` → `f5c7c08a30fa161b90a91b4d6a961359f812ff15` (tag peel must match pinned SHA). Historical integration lineage (`feature/hlm-unified-direction-integration-v1` + cross-lock anchor `7076c08a`) remains available for preservation tests only.  
Local hooks: `.githooks/pre-commit` → ROOT guard only (no historical worktree delegation).

Production dashboard runtime (:3000) remains **runtime**; restart and REAL arming require separate operator approval per [AGENTS.md](../../AGENTS.md) and [DASHBOARD_RESTART.md](../../DASHBOARD_RESTART.md).