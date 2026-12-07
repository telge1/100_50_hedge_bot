# HLM_P2_DEVELOPMENT_CHECKPOINT_READY_FOR_P3

**Zielstatus:** `HLM_P2_DEVELOPMENT_CHECKPOINT_READY_FOR_P3`  
**Branch:** `feature/hlm-state-machine-p2`  
**Basis:** `0e261c3e` (P2C fail-closed acceptance verified docs)  
**Independent review reference:** `14cf82a4`  
**Regression:** **341 passed** (335 vorher + 6 Minimal-Patch-Tests), 13 deselected  
**Deploy / Restart / Live Writes:** Nicht freigegeben

---

## Minimal final patch

| Bereich | Umsetzung |
|---------|-----------|
| Snapshot freshness | `SNAPSHOT_MAX_AGE_SEC` getrennt von `AUTH_MAX_AGE_SEC`; Timestamp-Validierung (fehlend/ungültig/zukünftig/zu alt); Identität `symbol`, `live_setup_id`, `trade_generation`; `rest_snapshot_before_exit_evidence` am Write-Boundary |
| REST manual exit | Ungebundene Sells nur mit belastbarem Entry-Zeitanker; `continue` wenn Anker fehlt (keine pauschale Fremd-Freigabe) |
| Write boundary | `confirm_hedge_cancel_at_write_boundary` unmittelbar vor jedem Cancel-Write in der Schleife |
| Re-hedge | `position_authority_usable_for_cancel` mit Session-Kontext |

---

## Neue Tests

`research_charts/tests/test_hlm_hedge_cancel_authorization_p2c_minimal_patch_v1.py`

- Alter REST-Snapshot mit `freshness="fresh"` abgelehnt  
- Veralteter Snapshot bei Evaluate abgelehnt  
- Setup-/Generation-Mismatch abgelehnt  
- Manueller Exit ohne Entry-Zeitanker abgelehnt  
- Eindeutiger manueller Exit nach Entry-Anker erkannt  
- Evidence-Änderung zwischen zwei Cancel-Writes blockiert zweiten Write  

---

## Commit SHA

**`3a7f472a`** — `feature/hlm-state-machine-p2`