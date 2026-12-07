# HLM_POSITION_AUTHORITY_P2A_INTEGRITY_VERIFIED

**Zielstatus:** `HLM_POSITION_AUTHORITY_P2A_INTEGRITY_VERIFIED`  
**Branch:** `feature/hlm-state-machine-p2`  
**Basis:** P2A Candidate `bfdd5579` + Integrity Review corrections  
**Regression:** **291 passed** (275 Baseline + 16 P2A Integrity Tests), 13 deselected  
**Deploy:** Nicht freigegeben — Datenintegrität P2A nur Candidate

---

## Review-Findings → Änderungen

| # | Finding | Umsetzung |
|---|---------|-----------|
| 1 | `list` missing/null/invalid als `[]` | `fetch_positions_read_result`: explizite `list`-Prüfung; `[]` nur bei gültigem Array |
| 2 | Normalizer `_row_size` → 0 | Strikte Validierung Symbol/Idx/Side/Size; `ok=False` ohne Flat-Inferenz |
| 3 | Unknown ≠ 0 | Authority: `current_*_qty=None`; `last_confirmed_*` separat; `failed_read_timestamp` |
| 4 | Trade Generation | Store-Key `{symbol}:{live_setup_id}:{trade_generation}` |
| 5 | WS stale ≠ REST stale | Veralteter WS nur `ws_position_hint_stale_ignored`; REST-State unverändert |
| 6 | Strict read adapter | Produktiv: `fetch_positions_read_result`; Test-Doubles explizit; kein unsicherer `[]`-Fallback |
| 7 | REST flat ≠ Exit | `long_rest_observed_flat` Fakt; `long_exit_authoritative=False` immer (P1C) |
| 8 | Integration | `resolve_long_position_for_hedge_tick` → `ingest_rest_reconcile` + `position_authority` im Assessment |
| 9 | Tests | `test_hlm_position_authority_p2a_integrity_v1.py` (+ bestehende P2A-Suite) |

---

## Produktive Pfade (Ist P2A)

| Funktion | Strict REST | Position Authority |
|----------|-------------|-------------------|
| `HlmLiveRealExecutor.reconcile_positions` | ✅ `hlm_positions_read_v1` → `fetch_positions_read_result` | — |
| `normalize_reconcile_positions_bundle` | — | indirekt |
| `hlm_reconcile_positions_probe_v1` | via reconcile | — |
| `hlm_autonomous_worker_v1` (position probe) | via reconcile | — |
| `resolve_long_position_for_hedge_tick` | via `executor.reconcile_positions` | ✅ `ingest_rest_reconcile` |
| `ingest_rest_reconcile` (direkt) | Tests / Tick oben | ✅ |

**Nicht integriert (bewusst P2A-Scope):** Cancel-Policy, Coordinator, zusätzliche REST nur für Logging.

---

## Geänderte Dateien (Integrity Pass)

- `fixed_cycle_hedge_bot/order_manager.py`
- `dashboard/research_charts/hlm_reconcile_positions_normalize_v1.py`
- `dashboard/research_charts/hlm_position_authority_v1.py`
- `dashboard/research_charts/hlm_positions_read_v1.py`
- `dashboard/research_charts/hlm_reconcile_positions_probe_v1.py`
- `dashboard/research_charts/hlm_hedge_cancel_position_confirm_v1.py`
- `dashboard/research_charts/tests/test_hlm_position_authority_p2a_integrity_v1.py`
- `dashboard/research_charts/tests/test_hlm_position_authority_p2a_v1.py`
- `hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh`

---

## Commit SHA

**`93a13f4e`** — `feature/hlm-state-machine-p2` (gepusht)