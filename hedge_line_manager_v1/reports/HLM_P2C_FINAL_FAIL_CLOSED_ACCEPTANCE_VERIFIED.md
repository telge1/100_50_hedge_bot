# HLM_P2C_FINAL_FAIL_CLOSED_ACCEPTANCE_VERIFIED

**Zielstatus:** `HLM_P2C_FINAL_FAIL_CLOSED_ACCEPTANCE_VERIFIED`  
**Branch:** `feature/hlm-state-machine-p2`  
**Basis:** `173668e8` (P2C Integrity Verified)  
**Regression:** **335 passed** (324 vorher + 11 Fail-Closed-Negativtests), 13 deselected  
**Deploy:** Nicht freigegeben

---

## Review-Korrekturen

| Bereich | Umsetzung |
|---------|-----------|
| Entry-Referenz | Kein `exit_qty` als Entry-Fallback; nur `cumExecQty`; Recovery ohne Entry-Anchor → kein Full Exit |
| Generation/Zeit | `trade_generation` Pflicht; Exits vor Entry-Anker verworfen; Worker: Exec nur bei passender Order-Link-Generation + `exec_id` |
| Execution Identity | Kein `rest-{time.time()}`; dedupe per `execId`; partielle WS blockiert REST nicht |
| Cancel-Validation | `confirm_hedge_cancel_at_write_boundary` vor Write; `UNKNOWN/CONFLICTING/STALE/READ_FAILED` blockieren; `_dec_strict` |
| Re-Hedge Authority | `position_authority_usable_for_cancel` — stale/conflict → REST-Reconcile (nicht nur `None`) |
| REST Contract | `fetch_execution_list_result` + Pagination/`startTime`; `positionIdx` via Order-History wenn fehlt |

---

## Tests A–J

`test_hlm_hedge_cancel_authorization_p2c_fail_closed_v1.py`

---

## Commit SHA

**`14cf82a4`** (Implementierung), **`bb2b6711`** (Report) — `feature/hlm-state-machine-p2` (gepusht)