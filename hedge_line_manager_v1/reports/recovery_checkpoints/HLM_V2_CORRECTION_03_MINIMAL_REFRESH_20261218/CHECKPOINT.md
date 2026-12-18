# HLM V2 Correction 03 — minimal productive refresh (ready for deploy approval)

**Status:** `HLM_V2_CORRECTION_03_MINIMAL_REFRESH_READY_FOR_DEPLOY_APPROVAL`  
**Timestamp (UTC):** 2026-12-18  
**Protocols:** Global **V1.0.2**; HLM **V5**; **CONTROLLED**.

## Scope (single condition)

**File:** `dashboard/static/js/research/hlm_hedge_manager_v1.js`  
**Change:** `} else if (fpChanged) {` → `} else if (sessionLive || fpChanged) {` in `refreshRealState` overlay scheduling.

Fingerprint variable, panel refresh, session-end branches, and early fingerprint commit **unchanged**.

## Integrity

| Artifact | SHA256 |
|----------|--------|
| Original (frozen production) | `9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44` |
| Candidate | `d953cc4d3533cb6ad584e29392516ceda02aed8a2913ff6b765565b5c0056c6d` |

## Combined corrections

| ID | Role |
|----|------|
| C01 | Partial TP `composed_overlays` append (separate deploy) |
| C02 | Uncertain-amend drag UI completion (`research_charts.js`) |
| C03 | Active-session poll schedules overlay refresh even when order-map fingerprint unchanged |

## Remote preservation

Git: docs, diff, SHA manifests, harnesses, and full JS payloads (&lt;256 KiB hygiene limit). See `DEPLOY_AND_ROLLBACK.md`.