# HLM V2 terminal order chart binding — DISARMED production deploy

**Status:** `HLM_V2_TERMINAL_ORDER_BINDING_REAL_ARMED_OPERATOR_TEST_PENDING`  
**Classification:** DISARMED three-file deploy → REAL systemd re-arm (operator RESET accepted 2026-12-17)

## Candidate authority

| Field | Value |
|-------|--------|
| Commit | `f3f0b9ca7089e8824dff8f63bb0a5d9a52f34fec` |
| Prior CR/RH commit | `f05eb416847337f763d757fe0e22fe37951d0de8` |
| Deploy tag | `recovery-deploy-hlm-v2-terminal-order-binding-disarmed-20261217T1433Z` |

## Artifacts

| Artifact | Path |
|----------|------|
| Three-file predeploy manifest | `manifests/deploy_runtime_three_predeploy.sha256` |
| Three-file candidate manifest | `manifests/deploy_runtime_three_candidate.sha256` |
| Seven-file post-terminal manifest | `manifests/deploy_runtime_seven_post_terminal.sha256` |
| Production backup | `dashboard/backups/hlm-v2-terminal-order-chart-binding-predeploy-20261217T1433Z` |
| Evidence | `DEPLOY_EVIDENCE.md` |

## Mixed runtime preservation

- **GOLDEN six:** unchanged (hashes per `HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217.md`)
- **CR/RH six non-lifecycle files:** unchanged bytes vs `f05eb416`
- **Lifecycle integration:** advanced to `f3f0b9ca` (terminal chart retire + repair hook)