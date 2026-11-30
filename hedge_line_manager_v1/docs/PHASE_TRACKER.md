# HLM V1 — Phase Tracker

**Master-Plan:** Revision 1.1 — siehe `MASTER_PLAN.md`  
**Legende:** `NOT_STARTED` | `IN_PROGRESS` | `PARTIAL` | `PASS` | `BLOCKED`  
Bestehende Implementierungen (z. B. P6/P7) sind **nicht** automatisch abgenommen; Abnahme erst nach Canonical Code Audit (B1/B2) und jeweiliger Phasenfreigabe.

Aktualisiert: HLM-AUTO-V2 (2026-11-30).

| Phase | ID | Beschreibung | Status | Freigabe | Notizen |
|-------|-----|--------------|--------|----------|---------|
| **A** | A1 | Master-Plan und Regeln dauerhaft speichern | **PASS** | A1C | SHA 98a292cd…, 15732 B; Report `HLM_A1C_SPEC_INTEGRITY_REPORT.md` |
| **A** | A2 | Read-only Git/Workspace-Audit, Baseline | **PASS** | AUTO-V1 | Report `HLM_A2_WORKSPACE_AUDIT.md` |
| **B** | B1 | Kanonische Order-Engine/Listener auditieren | **PASS** | AUTO-V1 | `CANONICAL_CODE_MAP.md` B1 |
| **B** | B2 | Bestehende HLM-Module auditieren | **PASS** | AUTO-V1 | `CANONICAL_CODE_MAP.md` B2 + S-Map |
| **C** | C1 | Positionen (read-only) | **LOCAL_VERIFIED** | C-LIVE | DOGEUSDT Live REST 2026-11-30 |
| **C** | C2 | Instrumente | **LOCAL_VERIFIED** | — | public cache |
| **C** | C3 | Fee/Margin/Account | **LOCAL_VERIFIED** | C-LIVE | fee/wallet/info Live |
| **C** | C4 | Order-Reconciliation | **LOCAL_VERIFIED** | C-LIVE | 0 orders DOGE; OM dual filter |
| **D** | D1 | Fast Execution | **LOCAL_VERIFIED** | D-WORKER | WS + `hlm_fast_execution_v1` |
| **D** | D2 | Full Execution | **LOCAL_VERIFIED** | D-WORKER | merge + worker engine |
| **D** | D3 | Position Sync | **LOCAL_VERIFIED** | D-WORKER | WS position + REST reconcile |
| **D** | D4 | Ledger/Dedupe/Recovery | **LOCAL_VERIFIED** | D-WORKER | persistent worker ledger |
| **D** | D5 | BE-Parität | **LOCAL_VERIFIED** | D-WORKER | nach Fill in worker tests |
| **E** | E1 | Full Long TP | **LOCAL_VERIFIED** | — | dry + adapter prepare |
| **E** | E2 | Full Short SL | **LOCAL_VERIFIED** | — | dry + adapter prepare |
| **E** | E3 | Cancel & Replace | **EXCHANGE_VERIFICATION_PENDING** | — | prepare only |
| **E** | E4 | Dynamischer BE | **LOCAL_VERIFIED** | — | dry sync |
| **E** | E5 | Browser-Verifikation | **BLOCKED** | — | BROWSER_VERIFICATION_PENDING |
| **F** | F1,F2,F4,F6 | Hedge math / accounting | **LOCAL_VERIFIED** | — | `hlm_hedge_targets_v1` + ledger |
| **F** | F3,F5 | Close-Rest / Repeat | **BLOCKED** | — | KI-003 |
| **G** | G1–G3 | Emergency prepare | **LOCAL_VERIFIED** | — | no API writes |
| **G** | G4–G5 | Close All live / manual recovery | **EXCHANGE_VERIFICATION_PENDING** | — | — |
| **H** | H1,H3,H5 | Dedupe / partial | **LOCAL_VERIFIED** | — | persistent dedupe |
| **H** | H2,H4,H6 | WS / zombie live | **EXCHANGE_VERIFICATION_PENDING** | — | — |
| **I** | I | Vollständige praktische Verifikation | **BLOCKED** | — | HLM_AUTO_V1_LIVE_VERIFICATION_REQUIRED |
| **J** | J | Regression, Commit/Push/Tag (freigegeben) | **NOT_STARTED** | Nutzer | AUTO: kein Commit |

## Hinweis Live-Tests

Laut Master-Plan Revision 1.1: praktische Exchange-Tests **Bybit Live**, kein verpflichtendes Testnet. Jeder Echtgeldtest = eigene Freigabe (Symbol, Größe, Aktionen, Limits).