# P1 — TG36 partial TP observability (READ_ONLY)

**Scope:** Document only. No response-shape changes.

## Successful amend vs frontend “rejected” label

- **Backend:** Later `live_real_partial_tp_amend` cycles returned `ok: true` with exchange writes and confirmation; lifecycle/order_map reflected the updated trigger.
- **Frontend trace (`chart_frontend_drag_release`):** REAL exit overlay drags recorded `returned_preview_revision: null` and a **rejected** presentation outcome while the chart rolled back or did not advance the preview watermark.
- **Mismatch:** Observability and revision acceptance are tied to **preview revision + watermark** on REAL overlay drag responses, not to amend `ok` alone. A successful native amend does not always carry a passive preview bump in the same HTTP response, so the UI can label the drag “rejected” even when the exchange order updated.

## First failed amend at 2026-12-21T10:32:17Z

- Monitor: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG24_AB_PRODUCTION_DEPLOY_20261220/manual_long_monitor_20261220.log`
- E2E trace at **10:32:16.927Z:** `opening_writes_blocked_true` (`hlm-ev-69bb7a53a23e46fbb54a`).
- **Cause:** Coordinator / opening-writes gate blocked the trigger amend before a successful exchange submit (`actual_exchange_writes: 0`). `execute_partial_tp_native_trigger_amend` returns `chart_rollback: true` when `amend_out.ok` is false or writes ≤ 0 (`hlm_live_partial_tp_native_amend_v1.py`).
- **Not** a stale preview revision on the first attempt; the block was write-authorization at that instant, not a wrong price confirm on a completed amend.