# HLM V2 TG28-C — native position TP/SL exit ownership

**Baseline:** `772058771c9229922b2fe03b77f3fcb8e6440e79`  
**Pre-change recovery tag:** `recovery-pre-hlm-tg28-c-native-exit-ownership-20261220T1708Z`  
**Scope:** Bind HLM-dispatched native `trading-stop` TP/SL exchange `orderId` to `exit_legs` for execution ownership (TG28 closure RCA).

## Change summary

- `hlm_native_exit_order_binding_v1.py`: WS correlation (`native_exit_bind_pending`, trigger vs REST-confirmed price, positionIdx/stopOrderType/side).
- `find_session_order_id_bindings`: `exit_legs.long_tp` / `short_sl` → `MAIN_LONG_CLOSE` / `HEDGE_FINAL_CLOSE`.
- Order authority: owned native exits without `live_line_ref`; WS ingest binds before ownership; session persist on bind.
- `build_exit_leg_record`: sets `native_exit_bind_pending` on successful trading-stop leg writes.

## Rollback

Revert TG28-C commit; reset to `recovery-pre-hlm-tg28-c-native-exit-ownership-20261220T1708Z`.

## Final integration checkpoint (2026-12-20)

- **Tests only:** `test_hlm_tg28_c_final_integration_v1.py` + `ROOT_CAUSE_REVIEW_FINAL_INTEGRATION.md`
- **Tag (post-commit):** `HLM_V2_TG28_C_FINAL_INTEGRATION_VERIFIED_20261220`
- **Application candidate unchanged:** `d3407c25`

## Not in scope

Production deploy, session reset, manual accounting overwrite, TG28-A reconcile classification (preserved).