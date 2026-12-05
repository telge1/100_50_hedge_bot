# CHECKPOINT — HLM_DYNAMIC_REHEDGE_REGRESSION_VERIFY_20261205

**Status:** `HLM_DYNAMIC_REHEDGE_REGRESSION_VERIFIED_ACTIVATION_READY`

| Item | Value |
|------|--------|
| Baseline | `f020d632` / tag `stable-hlm-close-rest-native-amend-deployed-ready-20261205` |
| Candidate | `a21dbc31` (includes `74dd6d6b`) |
| Pre-fix parity | 7 failed / same tests baseline & candidate |
| Post-fix candidate | 201 passed, 8 deselected (main repo) |
| Production | Re-Hedge OFF; no restart; no exchange writes |

Reports:

- `hedge_line_manager_v1/reports/HLM_DYNAMIC_REHEDGE_REGRESSION_VERIFIED_ACTIVATION_READY.md`
- `files/regression_*_*.txt`