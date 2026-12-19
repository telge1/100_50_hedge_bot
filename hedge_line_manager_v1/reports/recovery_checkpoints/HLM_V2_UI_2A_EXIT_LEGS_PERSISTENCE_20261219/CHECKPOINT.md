# HLM V2 UI-2A — exit_legs persistence correction

## Baseline

- **Pre-change:** `54c4af66` · tag `recovery-pre-hlm-ui-2a-exit-legs-persist-20261219T122116Z`
- **Prior RCA baseline:** `e3a36f6d` (Agent 1 UI-1D landed on canonical `hlm-v2` before this edit; worker bridge unchanged in that commit)
- **Scope:** Correction A only — scoped persist of confirmed `exit_legs` + `applied_exit_revision` in `hlm_live_real_worker_bridge_v1.py`
- **Not in this commit:** Corrections B–F (Partial TP hide, initial TP suppress, Trading Box, Close Rest, logging)
- **Coordination:** Agent 1 UI-1D/chart-drag files were already committed at `54c4af66`; this commit does not stage them

## Root cause

After `_persist_exit_legs`, initial-TP and dynamic-BE sites called `persist_real_session_patch(..., sess_doc)`. `merge_session_doc_patch` replaces non-`order_map` keys, so the in-memory session (empty/stale `exit_legs`) overwrote confirmed LONG TP and SHORT SL.

## Change

`_persist_exit_legs_and_applied_revision` writes only `exit_legs` and/or `applied_exit_revision`. Both initial-TP and dynamic-BE sites use it. Skip-path revision persist no longer writes the full session document.

No trading-decision or exchange-write changes. Overlay builders and drag handlers unchanged; they read confirmed prices from persisted `exit_legs`.

## Reproduction (before correction)

```text
test_full_session_document_patch_wipes_confirmed_exit_legs  PASSED
```

Full-document patch after `_persist_exit_legs` leaves `exit_legs == {}`.

## Regression (automated)

```bash
cd dashboard && python3 -m pytest research_charts/tests/test_hlm_ui2a_exit_legs_persistence_v1.py -q
# 9 passed

python3 -m pytest tests/hlm_v2/test_real_session_store.py \
  tests/hlm_v2/test_real_start_session_revision_conflict.py \
  tests/hlm_v2/test_position_authority_persist_generation_guard.py \
  tests/hlm_v2/test_worker_dependent_pa_persist_block.py -q
# 14 passed (store) + persist-related modules
```

Overlay chart payloads (`append_real_be_exit_overlays` / `append_hlm_exit_overlays`) receive confirmed LONG TP and SHORT SL with `draggable=True`.

## Known unrelated

`test_hlm_real_be_exit_overlay_integration_v1.py` exchange-write cases (`test_tg9_sync_persists_both_confirmed_legs`, `test_independent_native_exit_drag_paths`) fail on pytest `HLM_FORBID_LIVE_EXCHANGE_WRITES` isolation. They do not import the worker-bridge persist helper. Not introduced by Correction A.

## Production

No deploy. No restart. No live exchange writes.
