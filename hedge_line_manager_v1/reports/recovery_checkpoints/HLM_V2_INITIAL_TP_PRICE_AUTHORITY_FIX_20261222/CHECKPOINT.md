# INITIAL_TP_PRICE_AUTHORITY_FIX — DEV checkpoint

**Protocols:** Global Master Development Protocol V1.0.2 · HLM Master Operating Protocol V5 · **CONTROLLED**  
**Baseline:** `1ad594282a0a242207260e17973415da3e9e4255` (`hlm-v2`)  
**Status:** **`INITIAL_TP_PRICE_AUTHORITY_FIX_DEV_VERIFIED`** (finalization commit on `hlm-v2`)

## Functional scope

1. **Exchange authority** — Option A: align preview/exit from exchange-confirmed `long_tp` without W4 chart coupling; exit-state-only path after rejected amend.
2. **Worker race** — REAL initial-TP drag: `persist_exit_state=False` until exchange-confirmed amend persists.

## Modules

| File | Role |
|------|------|
| `hlm_live_initial_long_tp_authority_v1.py` | Exchange authority |
| `hlm_live_preview_sync_v1.py` | `persist_exit_state` on drag apply |
| `hlm_live_preview_drag_v1.py` | Session load + REAL persist guard |
| `test_hlm_initial_tp_price_authority_fix_v1.py` | Authority regression (13) |
| `test_hlm_initial_tp_worker_window_authority_v1.py` | Worker window regression (8) |

## Recovery

| Item | Ref |
|------|-----|
| Pre-change tag | `recovery-pre-initial-tp-price-authority-fix-1ad59428-20261222T0905Z` → `1ad59428` |
| Post-change tag | `recovery-post-initial-tp-price-authority-fix-20261222` (on DEV_VERIFIED commit) |
| DEV_VERIFIED tag | `HLM_V2_INITIAL_TP_PRICE_AUTHORITY_FIX_DEV_VERIFIED_20261222` |

## Evidence

- `VERIFICATION_EVIDENCE_AGENT1.md`
- `VERIFICATION_EVIDENCE_AGENT3.md`
- `WORKER_RACE_CORRECTION_EVIDENCE.md`
- `BASELINE_REGRESSION_NOTES.md`

## Integration note

Performance P1 (`d37f189e`) integrated **locally after** this commit per operator plan — see `HLM_V2_AUTHORITY_PERFORMANCE_P1_INTEGRATION_20261222/` — **not pushed** until Agent 2/3 integration sign-off.