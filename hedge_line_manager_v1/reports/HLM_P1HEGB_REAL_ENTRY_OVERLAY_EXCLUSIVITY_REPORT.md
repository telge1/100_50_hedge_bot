# HLM P1HE-GB — REAL Entry Overlay Exclusivity & Latency

**Target:** `HLM_P1HEGB_REAL_ENTRY_OVERLAY_EXCLUSIVITY_PASS`  
**Status:** `HLM_P1HEGB_REAL_ENTRY_OVERLAY_EXCLUSIVITY_PASS` (pytest + Playwright, no live exchange writes)  
**Base:** P1HE-G `2a7f6bcb` · P1HE-GA audit accepted · Production **not** restarted in GB

## 1. Overlay exclusivity

- New `hlm_entry_overlay_exclusivity_v1.py`: strips `long_limit_prepared` whenever REAL/pending coordination is active; drops stale `long_limit_real` by generation when metadata present.
- `append_real_limit_entry_overlay`: strips prepared rows before appending REAL; metadata includes `entry_order_link_generation`, `order_link_id`, `drag_handler`, `hit_test`.
- `append_manual_lab_prepared_overlays`: refuses prepared when live session pending (session load).
- **Frontend:** `mergeHlmEntryOverlayExclusivity` on overlay load; **local block** of prepared drags when pending (no HTTP); `bumpHlmOverlayFetchGeneration` on REAL START to drop stale async responses.
- **Frontend audit:** `POST /api/research/hlm/entry/drag/frontend-audit` → JSONL (no exchange). Chart blocks prepared pointer-down under REAL pending (`pointer_down_blocked_local`); parent blocks stale prepared drag release (`release_blocked_local`, `prepared_overlay_exclusive_real_pending`).

## 2. Readonly open orders

- `fetch_open_orders` now exposes `price`, `updatedTime`, `createTime`.
- `_signed_get` delegates to canonical `order_manager._get` (fixes P1HE-GA `retCode 10004` hand-sign bug). GA audit subprocess built query strings outside OM urlencode/SIGN-TYPE-2; readonly history/open-order reads must use the same signer as live amend — not ad-hoc HMAC on raw query text.
- `fetch_order_history_readonly` added (same signer).

## 3. g4 amend latency (~3.3 s backend, audit `09:40:11Z`)

| Span (ms) | Component |
|-----------|-----------|
| 0–393 | Lock + first open-order read + pre-amend bind |
| 394–708 | Preflight (incl. **one** ticker/bid-ask read) |
| 709–1095 | Amend dispatch → exchange ACK |
| 1095–1418 | Price confirm (open-order poll, **not** 8 s terminal) |
| 1418–3299 | **Session + preview persistence** (`save_real_session`, `rebuild_order_preparation`, `_persist`) |
| REST | **2 reads**, **1 write** (audit timing) |

P1HE-GB adds explicit timing marks `session_persist_*` / `preview_persist_*` for future tuning. Preflight reuses a single `fetch_limit_amend_quote_snapshot` call per amend (no duplicate ticker in preflight).

## 4. Tests

- `test_hlm_p1hegb_entry_overlay_exclusivity_v1.py` — exclusivity, readonly price fields, frontend audit.
- Prior P1HE-G amend tests unchanged.
- Browser: `hedge_line_manager_v1/tools/p1hegb_overlay_exclusivity_browser.mjs` (Playwright health + merge harness).

## 5. Production

No restart in this phase — deploy after operator approval.

## 6. Recovery

- **Git tag:** `HLM_P1HEGB_REAL_ENTRY_OVERLAY_EXCLUSIVITY_PASS`
- **Checkpoint:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1HEGB_OVERLAY_EXCLUSIVITY_20261204/`