# HLM — hedge close 25% drag recovery — deployed ready

**Status:** `HLM_HEDGE_CLOSE_25_DRAG_RECOVERY_DEPLOYED_READY`  
**Date (UTC):** 2026-12-06  

## Verbindliche Referenzen

| Referenz | SHA / Wert |
|----------|------------|
| Scalar-Sync-Fix (unverändert) | **`a6b67d2a`** |
| Baseline restoration deploy | `2aa2df82` |
| Drag-Recovery (deployed) | **`49ac89f6`** |
| Recovery-Tag | `stable-hlm-hedge-close-25-drag-recovery-deployed-ready-20261206` |
| Production MainPID | **`3157530` → `3185124`** |

## Cache buster — Erklärung der Abweichung

| Asset | Vor Deploy (Production) | Nach Deploy |
|-------|-------------------------|-------------|
| `hlm_hedge_manager_v1.js` | `hlm-baseline-restoration-scalar-sync-20261206` | **gleich** (Scalar-Sync **a6b67d2a** vollständig erhalten) |
| `research_charts.js` | `hlm-baseline-prepare-transfer-v1` | **`hlm-hedge-close-25-drag-recovery-20261206`** |

Das letzte Production-Deployment (Baseline Restoration) hat **nur** den Manager-JS-Buster erhöht. `research_charts.js` blieb auf dem älteren Prepare-Transfer-Buster, obwohl der Report primär den Manager-Buster nannte. Dieses Recovery-Deploy bump **ausschließlich** `research_charts.js`.

## Minimaler Diff — Verifikation

| Kriterium | Ergebnis |
|-----------|----------|
| Keine zweite konkurrierende Drag-Implementierung | Ein Pfad: `dispatchHlmLivePreviewDrag` → `/api/research/hlm/live/preview/drag` |
| Ein mutierender Request pro Drag-Release | Unverändert im Release-Handler; Serialisierung verhindert parallele Doppel-POSTs pro Linie |
| Schnelle sequenzielle Drags nicht verloren | Per-Drawing-Promise-Chain (`_hlmLivePreviewDragChainByKey`) statt globalem Mutex |
| Stale revision → serverbestätigter Preis | `hlmLivePreviewDragRecoverStaleRevision` (Revision + GET preview + Overlays) |
| Keine blinden Wiederhol-POSTs | Kein Retry-Loop; Stale → adopt + refresh, kein erneuter Drag-POST |
| Andere Linien / REAL Native Amend | `hlm_hedge_manager_v1.js` **nicht** geändert; Amend-Pfad unverändert |

## Regression — PASS

**247 passed**, **13 deselected** — `recovery_checkpoints/HLM_HEDGE_CLOSE_25_DRAG_RECOVERY_20261206/files/regression_full_bundle.txt`

Browser:

- `HLM_BASELINE_OPERATOR_SCALAR_SYNC_VERIFIED` (Operator-Workflow, inkl. Drags)
- `HLM_HEDGE_CLOSE_25_DRAG_RECOVERY_VERIFIED` (3 sequenzielle Close-25-Preview-Drags, Harness — **keine** Production-Zeichnungen)

`files/browser_e2e_pytest.txt`

## Preflight — PASS (pre + post)

Flat DOGEUSDT, **0** open orders, keine REAL/pending Sessions, kein UNKNOWN reconcile, Worker online, Private WS authentifiziert, **0** Exchange-Writes während Preflight/Deploy.

- Pre: `files/exchange_readonly_snapshot_pre.json` (via preflight run)
- Post: `files/exchange_readonly_snapshot_post.json`

## Production runtime

| Item | Value |
|------|--------|
| Restart | **Ja** — Template-Cache-Buster (`research_charts.html`) erfordert `systemctl --user restart dashboard.service` |
| **MainPID** | **3185124** |
| Health | **200** (`/api/health`) |
| Cache busters (served static) | `research_charts.js?v=hlm-hedge-close-25-drag-recovery-20261206` · `hlm_hedge_manager_v1.js?v=hlm-baseline-restoration-scalar-sync-20261206` |
| Scalar-Sync assets | `files/post_restart_scalar_sync_asset_hits.txt` |
| Recovery JS assets | `files/post_restart_research_charts_asset_hits.txt` |
| HLM env | Unverändert (`pre_post_hlm_env.diff` leer) |
| Ports 3001/3002 | Unverändert |

State backup: `files/state_backup/` + `files/sha/backup_sha256.json` (pre-restart).

## Operator

1. Hard refresh mit **`hlm-hedge-close-25-drag-recovery-20261206`** (und bestehendem Manager-Buster).
2. Orange **HEDGE CLOSE 25%**-Linie mehrfach innerhalb gültiger Grenzen ziehen: **ein** POST pro Release, kein Zurückspringen, Preview/Chart/Trading-Box konsistent.
3. Ungültige Drags und andere Linien wie zuvor.

**Cursor hat auf Production keine PREPARE-, RESET-, Assign-, Drag- oder START-Aktionen ausgeführt.**

## Checkpoint

`recovery_checkpoints/HLM_HEDGE_CLOSE_25_DRAG_RECOVERY_20261206/CHECKPOINT.md`