# HLM WebSocket Heartbeat Cleanup V1

Date: 2026-12-30

## Root cause

A completed heartbeat task could retain its exception.
Awaiting it during cleanup raised the exception again
before clearing the task reference. Subsequent worker
attempts repeatedly encountered the same failed task.

## Correction

Clear the task reference before awaiting cleanup.
Consume and log completed task exceptions.
Use the same cleanup method in the run finalizer.
Preserve external cancellation and existing readiness gates.

## Verification

Focused regression cases: 8/8 passed.

Offline integration comparison:
- Baseline: 35 passed, 4 failed.
- Candidate: 35 passed, 4 failed.
- Identical failing test identifiers.
- No new failures observed.

Existing failures:
- test_rest_sync_accepts_both_physical_legs
- test_c_primary_entry_missing_execution_then_rest_recovery
- test_d_e_initial_tp_and_s9_from_verified_entry
- test_disarmed_panel_ensure_private_ws_ready_three_topics_no_exchange_writes

The complete integration suite is not green.
The original connection-loss trigger remains unconfirmed.
Actual Bybit reconnect and readiness require runtime verification.
No live exchange writes were performed during QA.
