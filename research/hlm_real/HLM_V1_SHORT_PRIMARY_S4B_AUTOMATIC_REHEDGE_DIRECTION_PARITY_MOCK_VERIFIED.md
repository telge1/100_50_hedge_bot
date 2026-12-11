# HLM V1 SHORT primary S4B — automatic re-hedge direction parity (mock)

**Acceptance:** `HLM_V1_SHORT_PRIMARY_S4B_AUTOMATIC_REHEDGE_DIRECTION_PARITY_MOCK_VERIFIED`  
**Pre-correction:** `recovery-pre-hlm-short-s4b-automatic-rehedge-direction-parity-20261211T1315Z` → `1c1de18c`  
**Prior S4B:** `HLM_V1_SHORT_PRIMARY_S4_HEDGE_LIFECYCLE_MOCK_VERIFIED` (unchanged)

## Root causes

1. **Placement validator** — `validate_rehedge_line_placement` required `rehedge_trigger < partial_tp_trigger` for all primaries (LONG continuation only). SHORT UP/UP chart lines with re-hedge above partial TP failed automatic staging or were bypassed via direct `prepare_line_order`.
2. **Reactive guards** — `detect_over_hedge`, full-hedge restoration, and close-rest cancel plans used LONG-primary hedge leg (short vs `0.5×long`) only; confirmed SHORT over-long (e.g. 300 LONG / 400 SHORT) did not block further opening writes.

## Parallel order staging (unchanged)

HLM may submit/stage partial TP and re-hedge in parallel after TP ack/binding (`TP_ACTIVE`). **No strict exchange-side fill dependency:** an independently exchange-active re-hedge can execute before partial TP fills. Chart price ordering (below partial TP for LONG, above for SHORT) mitigates intended sequencing but **does not guarantee** execution order. No new sequential staging or corrective market logic was added.

## Correction summary

| Area | LONG (preserved) | SHORT (added) |
|------|------------------|---------------|
| Automatic placement | re-hedge **below** partial TP | re-hedge **above** partial TP |
| `detect_over_hedge` | short > 50% long | long > 50% short |
| Full hedge restored | short ≥ target(long) | long ≥ target(short) |
| Re-hedge qty amend gate | hedge leg = short flat | hedge leg = long flat |

## Deferred

S5 primary SHORT TP, Combined BE, Dynamic BE, REAL SHORT START — unchanged.

## Focused verification

49 tests: new parity suite (placement, coordinator + `process_automatic_rehedge_v1`, over-hedge, sibling cancel, mock accounting), S4B/S4A, LONG `dynamic_rehedge`, `rehedge_after_tp_ack_staging`, `exit_order_coordination`.

Illustrative SHORT prices: entry `0.1000`, hedge `0.1010`, partial TP `0.1020`, re-hedge `0.1040` (re-hedge **above** partial TP). Prior report error: `0.50` is **above** `0.12`, not below.

**Reactive over-hedge (SHORT 400 / LONG 300):** blocks further **opening writes** and sets `opening_writes_blocked`; does **not** cancel or prevent fills on exchange-active orders already on the book.

## Exchange writes

0 (mock / gated tests only).