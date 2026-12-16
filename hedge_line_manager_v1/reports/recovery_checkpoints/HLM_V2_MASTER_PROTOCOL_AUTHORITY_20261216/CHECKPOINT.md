# HLM V2 — Master protocol authority on GitHub + Cursor rule acceptance

| Field | Value |
|-------|-------|
| **Classification** | `MASTER_PROTOCOL_AUTHORITY_PUBLISHED_OPERATOR_VERIFIED` |
| **Scope** | Protocol persistence and Cursor configuration acceptance only — **not** application or trading functionality |
| **Branch** | `feature/hlm-modular-v2-v1` |
| **Parent commit (cursor rule)** | `17587fc44c6b7262b2206d27de91b9cd2304c4be` |
| **Cursor rule path** | `.cursor/rules/000-master-protocol.mdc` (`alwaysApply: true`) |
| **Cursor rule recovery tag (preserved)** | `recovery-hlm-v2-master-protocol-cursor-rule-qa-pending-20261216T144200Z` → `17587fc4` |

## Authoritative protocol file

| Field | Value |
|-------|-------|
| **Path** | `src/hlm/Master_Prompt.md` |
| **Header** | MASTER OPERATING PROTOCOL **V4** — ROOT CAUSE FIRST |
| **Section 0A** | Present (binding root-cause-first policy) |
| **ACTIVE CONFIGURATION (§0)** | `CONTROLLED`; project_manager: CHATGPT; implementation_agent: COMPOSER_2_5; implementation_approval: OPERATOR; production_approval: OPERATOR; monitor: DISABLED |
| **SHA-256 (byte-identical publication)** | `f1f3bf67b17ebd7eaf42d246e775da4386537dfe4e17d7a06ecacbd55946a600` |

## Operator verification — automatic Cursor rule (workspace)

**Date:** 2026-12-16  

The operator personally verified in a **fresh Cursor chat** (neutral prompt, no mention of master protocol or file path) that the agent independently:

- Identified **protocol V4** and **Section 0A**
- Identified **CONTROLLED** mode and the mandatory development workflow
- Applied the master protocol gate via `.cursor/rules/000-master-protocol.mdc`

**Acceptance:** Automatic rule activation is **operator-verified for the current workspace** (`hlm-modular-v2.code-workspace` / V2 worktree) only.

The prior cursor-rule checkpoint remains labeled **QA_PENDING** on tag `recovery-hlm-v2-master-protocol-cursor-rule-qa-pending-20261216T144200Z`; this checkpoint records operator acceptance without moving or overwriting that tag.

## Sensitive-content pre-commit check

No API keys, tokens, private keys, credentials, or operator home paths were found in `Master_Prompt.md` (policy references to “secrets” only).

## Recovery tag (this checkpoint)

Recorded in commit message / operator handoff: see Git tag on the publication commit (unique name, not colliding with cursor-rule QA_PENDING tag).

## Targeted rollback (mandatory — no repo-wide checkout)

Do **not** use `git checkout <sha> -- .`, `git reset`, `git restore` or `git clean` across the repository.

**Rollback options:**

1. Remove only the two publication paths from a later commit (if no other changes are bundled), or  
2. `git revert <publication-commit-sha>` for the documentation-only commit, after operator approval.

Preserve all unrelated tracked and untracked work.

## Limitations

- Does not verify trading, REAL execution, or chart behavior.
- Does not resolve canonical integration worktree vs V2 preflight policy conflicts.
- Other worktrees/workspaces do not inherit Cursor rules unless their own `.cursor/rules` are configured.
- `Master_Prompt.md` absolute path in the Cursor rule remains worktree-layout specific.