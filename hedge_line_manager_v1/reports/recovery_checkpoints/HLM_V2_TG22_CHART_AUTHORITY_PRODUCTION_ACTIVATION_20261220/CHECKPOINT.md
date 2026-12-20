# HLM V2 TG22 chart authority — production activation (2026-12-20)

**Mode:** CONTROLLED / PRODUCTION_ACTIVATION  
**Authorized candidate:** `0d4e48d39aa53f0741f0a1b45acd24a208ee0f03`  
**Acceptance DEV_VERIFIED tag:** `HLM_V2_TG22_CHART_AUTHORITY_ACCEPTANCE_DEV_VERIFIED_20261220` → `0d4e48d3`

| Role | SHA / tag |
|------|-----------|
| **Prior production functional baseline** | `f6be4d6285274503feb38a36f43523bb3f2e7b83` |
| **Rollback target** | `f6be4d62` (redeploy + `systemctl --user restart dashboard.service` after flat preflight) |
| **Pre-change recovery** | `recovery-pre-hlm-tg22-chart-authority-20261220T0712Z` → `0f5a55a3` (doc-only parent) |

## Independent verification binding (preserved, not rewritten)

| Artifact | Location |
|----------|----------|
| Original integrated evidence | `../HLM_V2_TG22_CHART_AUTHORITY_DEV_VERIFIED_20261220/VERIFICATION_EVIDENCE.txt` (tag `HLM_V2_TG22_CHART_AUTHORITY_DEV_VERIFIED_20261220` → `e346a62e`) |
| Acceptance supplement | `../HLM_V2_TG22_CHART_AUTHORITY_DEV_VERIFIED_20261220/VERIFICATION_EVIDENCE_SUPPLEMENT_e346a62e.txt` |
| Acceptance commit evidence | `0d4e48d3` — ILTP hedge-bound drag regressions |

## Activation outcome

See `ACTIVATION_EVIDENCE.txt`. **BLOCKED** at pre-restart flat preflight (private WS `connected: false`). **No** `dashboard.service` restart performed.