# HLM V2 TG22 — Chart authority correction (dev verified)

**Assignment:** TG22 final chart authority correction  
**Functional baseline:** `f6be4d62` (full_hedge START-only split)  
**Operating mode:** CONTROLLED — no deploy, restart, or live exchange writes  

## Corrections

1. **LIVE-lane `list_hedge_lines` selection** during `real_session_active` (planned Partial TP / Re-Hedge visibility).
2. **Removed** initial TP sync from status polling (`list_hedge_lines` read-only).
3. **`persist_confirmed_initial_long_tp_to_preview_and_chart`** on exchange confirmation path (operator amend + worker INITIAL_LONG_TP_SYNC), parallel to hedge trigger persist.
4. **Initial TP drag routing** via shared `preview_strategy_editable.initial_long_tp` + `chart_line_unified` drawing identity (not `__HLM_INITIAL_LONG_TP_CHART` gate).
5. **Confirmed-price rollback** via `confirmed_initial_long_tp_trigger_revert`; server drag target routes `initial_long_tp` to trading-stop amend.

## Verification

- Integrated battery: `run_integrated_battery.sh` → `INTEGRATED_GATE_FAIL_FLAG=0`
- Module: `test_hlm_tg22_chart_authority_restoration_v1.py` (5 tests)
- **Acceptance supplement (functional SHA):** `VERIFICATION_EVIDENCE_SUPPLEMENT_e346a62e.txt` — integrated battery + 8 TG22 tests after acceptance regressions (preserves original `VERIFICATION_EVIDENCE.txt` on doc-only parent)
- **Client gate fix:** `previewStrategyPreSubmitEditable` initial LONG TP uses `chart_line_unified` only (production preview has 3 `action_lines`, ILTP on strategy + chart)

## Rollback

- Pre-change tag: `recovery-pre-hlm-tg22-chart-authority-20261220T0712Z` → parent doc-only `0f5a55a3`
- Functional parent: `f6be4d62`