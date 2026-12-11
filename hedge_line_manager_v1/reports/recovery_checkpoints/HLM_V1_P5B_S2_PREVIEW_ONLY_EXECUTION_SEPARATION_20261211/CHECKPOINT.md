# HLM V1 P5B-S2 — Preview-only execution separation

**Scope:** Prevent successful REAL pre-submit Partial TP and Re-Hedge preview drags from calling `execute_hedge_line_cr` in `live_drag`.

**Parent:** `3ff7e5a5068f2e2a6395681e1a8b4106cef73942` (P5B-S serialization)

**Pre-change tag:** `recovery-pre-hlm-p5b-s2-preview-only-separation-20261211T1242Z`

## Code change

- `hlm_live_preview_drag_v1.py`: On successful persisted presubmit-serialized drag, set `authoritative_presubmit_preview_only=True` and `actual_exchange_writes=0` (server-generated; not client-controlled).
- `hlm_live_service_v1.py`: Return before `execute_hedge_line_cr` when that flag is set; also skip CR when `ok` is false.

P5B-S `serialized_setup` path unchanged. ILTP, bound-order CR, DRAFT, worker, coordinator unchanged.

## Coordinator note (documented only)

`submit_line_order` for `hedge_close_25` checks `tp_gate.get("blocked")` while `require_coordinator_write_authorization` returns `authorized: False` on deny (entry/amend paths use `authorized`). Not changed in P5B-S2. **Not reachable** on the corrected presubmit preview-only route because `live_drag` no longer invokes CR/submit for that path.

## Tests

- `test_hlm_p5b_s2_preview_only_execution_v1.py` (service-level, mocked CR)
- Existing `test_hlm_p5b_serialization_safety_v1.py` + `test_hlm_p5b_chart_panel_corrections_v1.py`

## Rollback

Deploy baseline remains `8019b0ed`. Revert to pre-S2 tag or parent `3ff7e5a5` if only S2 is undesired.