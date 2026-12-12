# HLM V1 — Cross-Lock economic fee correction (dev verified, not deployed)

**Date:** 2026-12-12  
**Pre-change recovery tag:** `recovery-pre-hlm-cross-lock-economic-fee-correction-20261212T1310Z` → `b9a14263`  
**Post-verification tag:** `recovery-hlm-cross-lock-economic-fee-correction-verified-20261212T1315Z` → `7076c08a`  
**Production MainPID (unchanged):** `827459`  
**Production runtime (unchanged):** cumulative `49569960` + deployed Cross-Lock physical-leg `b9a14263` (`hlm_worker_external_position_closure_v1.py` @ `fed05d0f…`)  
**Disarmed:** yes — no deploy, restart, or archive edits in this correction scope.

## Problem

Cross-Lock sibling pass-through legs share one exchange `execId` but close separate physical orders. Each REST execution row and each Bybit closed-PnL record carried `0.00327732 USDT` fee. Policy `cross_lock_economic_fee_on_sibling_leg` zeroed the second leg when the fee numeric matched the first, understating tg20 fees by **0.00327732 USDT** (ledger **0.03605252** vs execution-row sum **0.03932984**).

## Narrow runtime correction

**File:** `dashboard/research_charts/hlm_worker_external_position_closure_v1.py`  
**SHA256 (candidate):** `477ba0dad69683d25c9778096f7d31044625007921b5fefdfcf43362d0f4b606`

- Replaced sibling identical-fee suppression with `cross_lock_fee_for_physical_leg`:
  - Default: book REST `execFee` per physical leg (`cross_lock_rest_fee_per_physical_leg`).
  - Book **0** only when attribution explicitly sets `single_economic_fee_confirmed: true` (operator evidence of one economic fee).
- Unchanged: composite ledger execution ids, physical-leg dedupe, ordinary exec dedupe, execId preservation.

## Historical archive correction (operator-run later — not executed on production)

**Module:** `dashboard/research_charts/hlm_historical_archive_fee_correction_v1.py`  
**SHA256 (candidate):** `e4f7f1c23afeda3714832046a020c88fe5e0785924777be7d7bf97c6ebc3ffe7`

**Archive (read-only reference):**  
`dashboard/research_charts/user_data/hlm_real_trade_archive_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_tg20_20261212T130035Z.json`

Sidecar key `historical_fee_correction_v1` — does **not** mutate `worker_trade_archive.fills`.

**Procedure:**

1. Copy archive to a dated backup path (preserve original bytes).
2. From dashboard venv, on the **copy** or with explicit operator authorization on production path:

```python
from decimal import Decimal
from pathlib import Path

from research_charts.hlm_historical_archive_fee_correction_v1 import (
    apply_archive_fee_correction_file,
    build_archive_fee_adjustment,
)

ARCHIVE = Path(
    "dashboard/research_charts/user_data/hlm_real_trade_archive_v1/"
    "DOGEUSDT_hlm-dogeusdt-baee881d-live_tg20_20261212T130035Z.json"
)

adj = build_archive_fee_adjustment(
    ledger_execution_id=(
        "3aec0b2f-e8a9-4edb-b8da-5fe6b1c71ed7#xl#2377f99b-c84c-4677-838f-32be23f9290e:1"
    ),
    incremental_fee_usdt=Decimal("0.00327732"),
    evidence={
        "source": "bybit_closed_pnl",
        "closeFee": "0.00327732",
        "order_id": "2377f99b-c84c-4677-838f-32be23f9290e",
        "exchange_exec_id": "3aec0b2f-e8a9-4edb-b8da-5fe6b1c71ed7",
    },
    operator="<operator>",
)

out = apply_archive_fee_correction_file(ARCHIVE, adj, operator="<operator>")
```

3. Re-run `apply_archive_fee_correction_file` with the same adjustment → expect `skipped: adjustment_already_recorded`.
4. Verify `historical_fee_correction_v1.recomputed_accounting`:
   - `fees_paid`: `0.03932984`
   - `realized_gross_pnl`: `-0.00625000`
   - `net_pnl`: `-0.04557984`
5. Confirm `worker_trade_archive.fills` byte-identical to pre-correction (six fills; 6th fill `fee` remains `"0"` in archived rows — economic correction is sidecar-only).

## Expected tg20 economics (post archive sidecar)

| Field | Value (USDT) |
|-------|----------------|
| Gross P&L | -0.00625 |
| Fees | 0.03932984 |
| Net P&L | -0.04557984 |

## Generation isolation (tg21)

- Active worker ledger: `trade_generation` **21**, `fills: []` (verified in `test_tg21_empty_ledger_unaffected`).
- Fee policy and archive sidecar apply only to external Cross-Lock apply path and explicit archive file mutation — no session/ledger writes in this task.
- tg20 external retirement + clean-start tests pass in isolation (`test_hlm_tg20_external_closure_historical_retirement_v1.py`).

## Focused verification

```bash
cd dashboard
pytest research_charts/tests/test_hlm_cross_lock_fee_and_archive_correction_v1.py \
  research_charts/tests/test_hlm_cross_lock_production_ledger_compat_v1.py \
  research_charts/tests/test_hlm_tg20_external_closure_historical_retirement_v1.py -q
```

**Result:** 14 passed (2026-12-12).

## Minimal production deployment delta (when authorized)

Deploy **only** `hlm_worker_external_position_closure_v1.py` (replace production hash `fed05d0f…` with candidate `477ba0d…`). No restart required until file is synced and operator restarts via `systemctl --user restart dashboard.service`. Archive correction remains a separate operator step.

## Rollback

- Runtime: redeploy prior `hlm_worker_external_position_closure_v1.py` from tag `recovery-hlm-cross-lock-shared-exec-accounting-verified-b9a14263` (`fed05d0f…`).
- Archive: remove `historical_fee_correction_v1` block from archive JSON using backup copy (sidecar only).