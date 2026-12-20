# HLM V2 WS-2 Variant A — private WS ensure on REAL UI + stale REST sync epoch (dev verified)

## Scope (approved)

- Idempotent `ensure` when operator selects REAL UI mode (`real_ui_mode_selected`).
- `mark_exchange_sync_complete` ignores stale `connection_epoch` (no downgrade / no false `exchange_synced`).
- Verification: latch retention across RESET SETUP block path; idempotent ensure reasons.
- **Excluded:** release API, release helpers, client ref, shutdown logic, worker lifecycle changes.

## Rollback

- Pre-change: `recovery-pre-hlm-ws2-variant-a-ensure-retention-20261220T0833Z` → `7125b2ae`
- WS-1 frozen: `HLM_V2_WS1_DISCONNECT_STATUS_CONSISTENCY_DEV_VERIFIED_20261220` → `7125b2ae`
- TG22 acceptance unchanged: `0d4e48d3`

## Regression

- `test_hlm_ws2_variant_a_private_ws_ensure_retention_v1.py`
- Integrated battery gate 9b (WS-1 + WS-2A)
- See `VERIFICATION_EVIDENCE.txt`

## WS-2B minimal correction (exchange sync epoch lock)

- **Baseline:** `305cccc2`
- **Change:** `mark_exchange_sync_complete` read–compare–merge under `hlm_worker.lock` via `save_worker_status_under_lock`.
- **Recovery:** `recovery-pre-hlm-ws2b-exchange-sync-epoch-lock-20261220T0845Z` → `305cccc2`
- **Regression:** `test_concurrent_stale_rest_sync_cannot_set_exchange_synced_on_newer_epoch`
- **Evidence:** `VERIFICATION_EVIDENCE_FINAL_FUNCTIONAL.txt` + preserved supplements