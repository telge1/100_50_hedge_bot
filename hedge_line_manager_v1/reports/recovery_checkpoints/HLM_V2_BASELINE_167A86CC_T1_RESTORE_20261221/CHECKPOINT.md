# HLM V2 baseline 167a86cc + T1 restore (DEV)

| Field | Value |
|-------|--------|
| Functional reference | `167a86ccbd4fa3491873a154db95653d3b8e58f5` |
| Prior blocked DEV | `ff112dd850ae930b64f1d228d27ead8c2d652995` |
| Pre-change tag | `recovery-pre-hlm-baseline-167a86cc-t1-restore-20261221T122438Z` → `ff112dd8` |
| Production | **No** deploy / restart / REAL activation |

## Restored (byte match `167a86cc`)

- `hlm_live_store_v1.py` — no `save_worker_preview_persist`
- `hlm_live_real_worker_bridge_v1.py` — worker tick uses `save_preview`
- `hlm_hedge_overlay_exclusivity_v1.py` — pre-TG36 C1 collection/overlay
- `hlm_live_terminal_order_chart_v1.py` — no F1/C1 helpers
- `hlm_hedge_manager_v1.js` — UI1b `skip_revision_accept` (167a86cc)

## Retained (T1 only)

- `hlm_trading_box_v2_authority_v1.py` — entry link generation order-map pick (`0a633a4d`)

## Removed machinery (not in tree after restore)

R1/R2 worker merge, C1 presentation collection hook, F1/F2, Q1/Q2.

## Outstanding TG36 defects (documented in tests)

Worker tick blind `save_preview` can regress revision and clobber operator chart lines (TG36/TG38 `test_outstanding_*`).

## Blocked candidates preserved

`0a633a4d`, `db5ad11d`, `ff112dd8` and tags under `HLM_V2_TG36_*` / `HLM_V2_TG38_*` remain in Git history.