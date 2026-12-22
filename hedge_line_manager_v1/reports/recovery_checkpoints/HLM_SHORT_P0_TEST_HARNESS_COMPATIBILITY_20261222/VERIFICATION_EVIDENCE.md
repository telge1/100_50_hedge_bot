# SHORT_P0_TEST_HARNESS_COMPATIBILITY — Verification Evidence (DEV_VERIFIED)

| Field | Value |
|---|---|
| Classification | **DEV_VERIFIED** — independent operator verification confirmed; implementation-agent re-run matches. |
| Worktree / branch | `/home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev` / `feature/hlm-v2-short-primary-dev` |
| Baseline (functional parent) | `1ad594282a0a242207260e17973415da3e9e4255` |
| **Verified harness commit** | `a0cd0845512ae67b9c1e99b383dabf16550f0bd3` |
| Canonical `hlm-v2` production root | Unchanged @ `1ad594282a0a242207260e17973415da3e9e4255` (no merge) |
| Pre-change recovery tag | `recovery-pre-short-p0-test-harness-compat-1ad59428-20261222T0909Z` → baseline |
| QA_PENDING tag (superseded for status) | `qa-pending-short-p0-test-harness-compat-a0cd0845-20261222T091208Z` → harness commit |
| DEV_VERIFIED tag | `HLM_V2_SHORT_P0_TEST_HARNESS_COMPATIBILITY_DEV_VERIFIED_20261222` → harness commit |
| Post-change recovery tag | `recovery-post-hlm-v2-short-p0-test-harness-dev-verified-20261222T0921Z` → harness commit |
| Scope file | `assignment_scope.v1` |

## Independent verification

- Operator confirmed **SHORT_P0_DEV_VERIFIED** after independent review of harness-only candidate `a0cd0845`.
- Finalization (evidence + tags + remote verify) authorized on `feature/hlm-v2-short-primary-dev` only; no merge to `hlm-v2`, no production activation.

## Preflight (SHORT worktree commits)

- Canonical preflight **BLOCKED** (`WORKTREE_PATH_MISMATCH`, `BRANCH_MISMATCH`) without override — expected for approved isolated SHORT worktree.
- Commits on this branch used operator-approved override for this assignment only (not persisted on production root).

## Baseline failures (before harness fix @ `1ad59428`)

- Lifecycle suite: 3 failed / 10 passed — `AttributeError: hlm_live_conditional_prepare_v1 has no attribute fetch_live_price_snapshot` (interface removed by commit `84ab75a0`).
- Parity suite: collection ImportError `CONFIRMED_ACTIVE` from `hlm_central_state_snapshot_v1` (canonical: `hlm.positions.constants`).
- One parity test masked by collection error; after import fix needed exchange-confirmed re-hedge fixture to satisfy productive contract.

## Candidate changes (test files only @ `a0cd0845`, no production code)

1. Parity suite: `CONFIRMED_ACTIVE` import → `hlm.positions.constants`.
2. Removed dead `fetch_live_price_snapshot` patches on `hlm_live_conditional_prepare_v1` (lifecycle + one parity test). No production function reintroduced. No assertion changes except fixture evidence.
3. Fixture amendment in `test_short_full_hedge_restored_cancels_obsolete_partial_tp` only: exchange-confirmed re-hedge evidence for productive lifecycle contract.

## Final verification results

### Harness commit `a0cd0845` (authoritative functional candidate)

```bash
cd dashboard
env -u BYBIT_API_KEY -u BYBIT_API_SECRET -u POOLS_OB_DELTA_BOT_ROOT \
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:..:../src \
  python3 -m pytest -p no:cacheprovider \
    research_charts/tests/test_hlm_short_primary_s2_direction_foundation_v1.py \
    research_charts/tests/test_hlm_short_primary_s3_entry_initial_hedge_mock_v1.py \
    research_charts/tests/test_hlm_short_primary_s3a_ownership_accounting_mock_v1.py \
    research_charts/tests/test_hlm_short_primary_s4a_direction_immutability_mock_v1.py \
    research_charts/tests/test_hlm_short_primary_s4b_hedge_lifecycle_mock_v1.py \
    research_charts/tests/test_hlm_short_primary_s4b_automatic_rehedge_direction_parity_v1.py \
    -q
```

**55 passed, 0 failed** (exit 0) — implementation-agent re-run 2026-12-22 during finalization.

### V2 (informational, same worktree @ `a0cd0845`)

- `tests/hlm_v2/test_direction_foundation.py` + `test_strategy_direction_parity.py`: **37 passed** (prior QA_PENDING run).

### LONG / REAL (limitations)

- P0 LONG anchor suites on baseline `1ad59428` had pre-existing failures unrelated to harness diff; not re-gated for this DEV_VERIFIED scope (harness-only).
- SHORT REAL block invariants preserved in tests; no REAL activation, no exchange writes, no deployment.

## Remote verification (2026-12-22 finalization)

| Check | Result |
|---|---|
| Evidence finalization commit (branch tip) | `470be0723fc3d2a2c39414079435f669a2aa0ef1` |
| `origin/feature/hlm-v2-short-primary-dev` | `470be0723fc3d2a2c39414079435f669a2aa0ef1` (verified `git ls-remote`) |
| DEV_VERIFIED tag peel | `a0cd0845512ae67b9c1e99b383dabf16550f0bd3` (verified `git ls-remote refs/tags/…^{}`) |
| Post-change recovery tag peel | `a0cd0845512ae67b9c1e99b383dabf16550f0bd3` (verified) |
| `origin/hlm-v2` | unchanged `1ad594282a0a242207260e17973415da3e9e4255` |

## Exclusions

- No P1 (Initial SHORT TP) implementation.
- No merge to `hlm-v2`.
- No production service or runtime change.