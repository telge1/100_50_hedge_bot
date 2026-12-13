# Phase 2a.3 — Read-only wallet and margin REST verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change checkpoint:** `a203c370da4ba4db812a90b0a6d3d5dc6ad64c47`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Legacy ownership

| Concern | Owner |
|---------|--------|
| REST fetch | `hlm_bybit_readonly_v1.fetch_wallet_balance` → `_signed_get(/v5/account/wallet-balance)` |
| Raw pass-through | No dedicated wallet normalizer in readonly module |
| Preflight available USDT | `hlm_live_preflight_v1._wallet_available_usdt` (coin USDT chain + `totalAvailableBalance`) |
| Readiness margin input | `hlm_live_readiness_v1.build_readiness` — `totalAvailableBalance` on first account row (`or "0"`) |
| Coalescing | `hlm_live_exchange_bundle_v1` → `coalesced_read(wallet:…)` |
| Auth | `assert_private_read_allowed` before OM (exception if blocked) |

**Account-mode semantics (documented, not interchangeable):**

- **Preflight `available_margin_usdt`** — coin-level USDT withdraw/balance chain, then account `totalAvailableBalance`.
- **Readiness `available_usdt`** — account `totalAvailableBalance` only (missing → `None`; present `"0"` → `Decimal(0)`).
- **Equity / wallet balance / margin balance** — distinct Bybit fields; V2 exposes each via `MonetaryAmount` without substituting zeros when missing.

## V2 extension

- `WalletReadResult`, `AccountWalletSnapshot`, `CoinWalletSnapshot`, `MonetaryAmount`, `MonetaryFieldState`
- `normalize_wallet_api_result`, oracle copies `wallet_available_usdt_from_legacy_wallet`, `wallet_total_available_for_readiness`
- `ReadonlyBybitRestTransport.fetch_wallet_balance`
- `BybitRestSnapshotPort.read_wallet`
- Bridge: `wallet_dict_via_v2`

## Fail-closed

| State | Legacy-shaped `ok` | Notes |
|-------|-------------------|--------|
| Success + data | `True` | `raw_result` preserved for `to_legacy_dict()` |
| Empty `list` on success | `False` / incomplete | `INCOMPLETE_DATA` — not confirmed zero |
| Auth blocked | `False` | No transport call |
| Exchange / transport error | `False` | Not zero balance |

REST port does **not** compute `margin_ok` or trading authorization.

## Equivalence evidence

- `test_exchange_bybit_rest_wallet_equivalence.py` — V2 oracle copies vs live `hlm_live_preflight_v1._wallet_available_usdt` on shared fixtures
- Readiness decimal helper tested on frozen fixture

**Limitation:** `fetch_wallet_balance` body at `599d08ef` is thin wrapper only; equivalence targets **consumer parsers** (preflight/readiness), not a separate legacy normalizer.

## REST cutover carry-forward (documentation only)

- Complete open-order pagination verification on legacy consumers
- Consumer checks for `read` outcome / completeness before treating empty as flat
- Direct `599d08ef` subprocess oracle for open orders where practical
- Review optional `triggerDirection` field parity
- Single cache/coalesce owner at cutover

## Gates (@ Phase 2a.3 commit)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **190 passed** (+10) |
| Legacy 62 ± `src` | **PASS** |
| Combined 49 | **PASS** |

## Verdict

`HLM_MODULAR_V2_PHASE2A3_READ_ONLY_WALLET_MARGIN_DEV_VERIFIED` when commit + tag pushed.