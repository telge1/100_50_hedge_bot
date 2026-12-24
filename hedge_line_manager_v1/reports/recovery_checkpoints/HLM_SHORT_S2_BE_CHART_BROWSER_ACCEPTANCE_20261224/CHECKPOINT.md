# SHORT S2 BE chart browser acceptance — STOP (QA_FAILED / BLOCKED)

**Mode:** CONTROLLED / APPROVED_INTEGRATION / DEV_ONLY  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-short-s2-browser-acceptance-dev`  
**Branch:** `dev/hlm-v2-short-s2-browser-acceptance-20261224`  
**Baseline:** `6c45d067` (S0/S1 integration QA_PENDING)  
**S2 cherry-pick:** `8dd2564b` → `a866081e`  
**Pre-recovery tag:** `recovery-pre-short-s2-browser-acceptance-6c45d067-20261224T1855Z` (remote-verified)  
**Final integration worktree:** unchanged @ `6c45d067`

## Status (finalization 2026-12-24)

**Functional S2 `a866081e` → `QA_PENDING`** (annotated tag + operator browser waiver).  
Harness/MJS secured in **separate commit** on branch tip; functional SHA **unchanged**.  
Automated SHORT browser A/B/C deferred to manual Live/Testnet per `OPERATOR_BROWSER_ACCEPTANCE_WAIVER.md`.  
S0/S1 integration @ `6c45d067` remains separate `QA_PENDING`.

## Automatisierte Verifikation (PASS)

| Gate | Result | Evidence |
|------|--------|----------|
| SHORT dynamic BE + TG26 routing tests | **24/24** | in-session pytest |
| R25-273 (bwrap --unshare-net) | **273/273** | `/tmp/short-final-integration-r25-273.RiXwg0Hd` |
| LONG TG26 browser drag QA (D) | **all_pass** | `tg26_browser_drag_qa.mjs` @ HEAD (`initial_long_tp`, `be_long_tp`, `be_short_sl`) |
| Trading box drag (LONG) | **1/1** | `test_drag_updates_preview_and_trading_box_v2` |

## Browser-Abnahme SHORT (A/B/C) — BLOCKER

**Root cause:** Bestehende Harness-Seed `POST /api/research/e2e/seed-tg26-integrated` (`phase: be_exits`) erzeugt nur **LONG-primary** Dynamic-BE-Overlays `long_tp` + `short_sl`.  
Es existiert **kein** genehmigter Seed für **SHORT-primary** `short_tp` + `long_sl` mit sichtbaren Overlays und produktivem `handle_exit_chart_event` → `live_real_exit_drag` (S2-Scope erlaubt keine Harness-Erweiterung).

Referenz-Pattern vorhanden: `hedge_line_manager_v1/tools/tg26_browser_drag_qa.mjs` (`runBeLegTest`, `simulateExitDrag`, `last-drag-handler`).

`test_dashboard_browser_start_verification` paint/SHORT-mirror: **skipped** (kein `hedge_line_manager_v1/tools/e2e-node` in diesem Worktree — Assets nur im kanonischen Checkout).

## Kleinster Testplan (nächste Freigabe, keine neue Architektur)

1. **Harness:** `seed-tg26-integrated` um Phase `short_be_exits` ergänzen (Spiegel `be_exits`: `exit_legs.short_tp` idx 2, `exit_legs.long_sl` idx 1, `preview.strategy.primary_side=short`, Overlay-IDs `overlay_id(setup,"short_tp"|"long_sl")`).
2. **Browser:** `tg26_browser_drag_qa.mjs` duplizieren → `short_be_chart_browser_acceptance.mjs`: Tests `short_tp`, `long_sl`, jeweils Trading-stop-Delta + `real_exit_drag.leg`; **C:** `page.reload()` + Overlay-Preisvergleich beider Legs ohne Kreuzkopplung.
3. Keine neuen pytest-Frameworks; Fake-OM-Harness + isolierte Ports wie TG26.

## Grenzen eingehalten

Keine Integration in `hlm-v2-short-final-integration-dev`; Agent-1-Worktree unberührt; SHORT START-Blocker unverändert; kein :3000/REAL.