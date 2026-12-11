# HLM V1 SHORT primary S3A — ownership and accounting (mock)

**Acceptance:** `HLM_V1_SHORT_PRIMARY_S3A_OWNERSHIP_ACCOUNTING_MOCK_VERIFIED`  
**Branch:** `feature/hlm-short-s2-v1` (worktree `hlm-p6-short-s2-dev`)  
**Pre-correction baseline:** `a5e8ac0a` (S3 mock entry + initial hedge)  
**Pre-change recovery tag:** `recovery-pre-hlm-short-s3a-ownership-accounting-20261211T1530Z` → `a5e8ac0a`

## Root cause

SHORT primary WS fills used tag `main-short-open` on the mock book and adapter, but worker/order ownership and order-link resolution did not register that tag. Confirmed fills were **quarantined**; mock book updated while worker ledger `short_qty` stayed 0.

## Corrections

1. **Ownership:** `main-short-open` → `MAIN_SHORT_OPEN` in worker and exchange order ownership maps.
2. **Mock adapter:** `main_short_open` → `main-short-open` WS tag on submission/fill events.
3. **Order link:** SHORT `live-entry` resolves via `main-short-open` (LONG `live-entry` unchanged).
4. **Worker engine:** `MAIN_SHORT_OPEN` entry-fill path (link-gen, session markers); after applied fills, persist ledger accounting to REAL session doc for SHORT-primary setups (preview- or action-derived), forcing `primary_side=short` when legacy session docs defaulted to LONG.

## Focused verification (mock)

| Scenario | Result |
|----------|--------|
| A — 400 SHORT + 200 LONG hedge; book/ledger/session; `mock_reconcile()` | Pass |
| B — Order-link `MAIN_SHORT_OPEN` / `MAIN_LONG_OPEN`; unknown quarantine | Pass |
| C — Duplicate SHORT WS fill dedup | Pass |
| D — S2/S3 SHORT tests + `test_hlm_main_long_open_intent_entry_fill_finalize_v1` | 31 passed |
| SHORT REAL START (`SHORT_PRIMARY_NOT_IMPLEMENTED`) | Pass (blocked) |

## Recovery

- **Pre-change:** `recovery-pre-hlm-short-s3a-ownership-accounting-20261211T1530Z` → `a5e8ac0a`
- **Post-correction:** `recovery-hlm-short-s3a-ownership-accounting-mock-verified-20261211T1630Z` → (implementation commit SHA)

## S4 verdict

**S4_BLOCKED** until operator authorizes S4 and confirms mock-only S3A behavior in any broader regression slice they require.

## Boundaries honored

No production deploy, no :3000 restart, no REAL SHORT arming, no S4/S5 implementation, no LONG-branch merge.