# HLM_SHORT_DYNAMIC_BE_CHART_BINDING — DEV checkpoint

| Field | Value |
|--------|--------|
| Assignment | SHORT dynamic BE chart binding (`short_tp` / `long_sl` drag dispatch) |
| Parent baseline | R24 `bfbce18bf3f20f4b3d999ea72d19f8caa6245ca2` |
| Branch | `dev/hlm-v2-short-dynamic-be-chart-binding-20261224` |
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-short-dynamic-be-chart-binding-dev` |
| Pre-recovery tag | `recovery-pre-short-dynamic-be-chart-binding-bfbce18b-20261224T1536Z` |

## Scope

Chart → exit-service → `live_real_exit_drag` allowlists for SHORT dynamic BE legs only. No planner/executor/accounting changes.

## Evidence (local)

- Focused exit-drag suite: see implementation agent report.
- Category-A module bundle + chart tests: `/tmp/short-dynamic-be-chart-binding-regression.log` (260 collected; chart-binding nodes pass).