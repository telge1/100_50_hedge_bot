# Operator waiver — SHORT automated browser acceptance (S2)

**Date:** 2026-12-24  
**Mode:** CONTROLLED / APPROVED_FUNCTIONAL_FINALIZATION / DEV_ONLY  
**Authority:** Operator explicit approval (`S2_FINALIZE_NOW`)

## Waiver

The operator **defers** completion of automated Playwright SHORT-primary Dynamic-BE browser acceptance (A/B/C: `short_tp`, `long_sl`, reload) to a **later isolated manual Live/Testnet acceptance**, where protocol permits.

## Rationale (accepted)

- Functional S2 candidate `a866081e` retains production chart binding; automated pytest and LONG TG26 browser legs passed on candidate.
- RCA (READ_ONLY, closed): no confirmed missing SHORT productive role wiring on `a866081e`; open automated failure attributed to harness/synthetic pointer hit-test (not re-opened in finalization).
- Independent QA may require manual Live/Testnet SHORT BE drag evidence before DEV_VERIFIED.

## Out of scope (unchanged)

- No DEV_VERIFIED from this waiver.
- No integration into final integration branch.
- No production or REAL on :3000.
- SHORT REAL START blockers unchanged.

## Functional QA_PENDING ref

See `QA_PENDING_FUNCTIONAL_S2.md`. Harness work is on a **separate commit** after `a866081e` on branch `dev/hlm-v2-short-s2-browser-acceptance-20261224`.