# HLM prepared-local RESET — historical `opening_writes_blocked` latch semantics (2026-12-13)

**Pre-change recovery tag:** `recovery-pre-hlm-prepared-local-reset-opening-latch-semantics-20261213T0845Z` → `88ec9914`

**Prior RESET candidate:** `e2c48a423784076d63ee1588790400caea700878`

**Deployed functional baseline (production):** `e8bdcbcda1546f4af1678d079fa83e9b77270f3f`

**Production:** not deployed.

## Correction

RESET gate only: `opening_writes_blocked` non-blocking for **prepared_local** when terminal idle lifecycle + `position_authority` confirmed flat + fresh REST flat (does not clear or mutate session latch).

**Immutable functional candidate:** `b01f3144259cdeb9867f691337c560e12d786fb8`

## Incident profile before/after (tg24 isolated fixture)

| | `e2c48a42` | New candidate |
|--|------------|----------------|
| `gate.ok` | false | **true** |
| `gate_profile` | exchange_lifecycle | **prepared_local** |
| Blockers | `session:opening_writes_blocked`, `worker:ws_not_ready` | *(none)* |
| Latch diagnostic | — | `historical_opening_writes_latch_non_blocking:s0_idle_entry_flat_reconciled_position_authority_confirmed_flat_rest_proven` |

## Runtime deploy surface vs `e8bdcbcd`

Single file: `dashboard/research_charts/hlm_safe_reset_setup_v1.py` — see `deploy_runtime.sha256`.

## Pool integrity

Unchanged SHA-256 vs production byte-deploy (`73ae3161…`, `dd774fcb…`, `42b4b58a…`).

## Verification

`focused_safe_reset_regression.txt` — 31 passed, 1 deselected (Playwright).