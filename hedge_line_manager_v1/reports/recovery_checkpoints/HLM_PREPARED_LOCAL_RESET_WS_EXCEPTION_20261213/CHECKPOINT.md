# HLM prepared-local RESET — WS exception (2026-12-13)

**Pre-change recovery tag:** `recovery-pre-hlm-prepared-local-reset-ws-exception-20261213T0815Z` → `206cac32978fe08d069a0af799def293a4b834d1`

**Deployed functional baseline (production DISARMED):** `e8bdcbcda1546f4af1678d079fa83e9b77270f3f`

**Production:** not deployed (no restart, no RESET).

## Problem

Operator RESET SETUP HTTP 400: `safe reset blocked: worker:ws_not_ready` with REST-flat DISARMED pre-START setup.

## Correction

`assess_safe_reset_flat_gate` — `worker:ws_not_ready` skipped only for **`prepared_local`** profile when all REST/session/execution-lock conditions hold; otherwise **`exchange_lifecycle`** (WS required).

`safe_reset_setup` — gate + commit under existing `serialized_setup(symbol, live_setup_id)` (same lock as `execute_start`).

## Serialization

Per-setup `threading.RLock` via `hlm_live_worker_queue_v1.serialized_setup` — RESET holds lock from fresh gate through purge/archive.

## Pool / overlay integrity vs `e8bdcbcd`

Unchanged blobs (git hash-object match):

- `dashboard/static/js/research/research_charts.js` → `5a5b553bfd5f69c72a7627f8572aba8a200b5dbc`
- `dashboard/static/js/research/hlm_hedge_manager_v1.js` → `09db0cf3024ea52fb4025f9fcf198422a27714fd`
- `dashboard/static/js/research/pd1_exact_origin_density_research_v1.js` → `cb71334e78f68f13c82613bd3b8124e73450ce9c`

## Verification

`focused_safe_reset_regression.txt` — 25 passed, 1 deselected (Playwright browser e2e).

## Candidate

**Immutable functional candidate:** `e2c48a42` (full: `e2c48a42…` — see `IMMUTABLE_CANDIDATE_SHA.txt`)

Runtime deploy surface vs `e8bdcbcd`: `dashboard/research_charts/hlm_safe_reset_setup_v1.py` only (see `deploy_runtime.sha256`, `deploy_runtime_delta_files_vs_e8bdcbcd.txt`).