# HLM P1HE-GB — Deploy Completion (Browser Pending)

**Target status:** `HLM_P1HEGB_DEPLOYED_BROWSER_PENDING`  
**Deployed commit:** `baa7d58c` (includes overlay exclusivity `0851a4b1` + E2E `baa7d58c`)  
**Recovery tag:** `HLM_P1HEGB_REAL_ENTRY_OVERLAY_EXCLUSIVITY_PASS`  
**Restart:** `systemctl --user restart dashboard.service`  
**No exchange writes** from deploy/E2E · Cursor audits: `HLM_AUDIT_READ_ONLY=1` + `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`

---

## E2E gate (pre-deploy)

Isolated Playwright + fake transport (`p1hegb_full_browser_e2e.mjs` / `hlm_p1hegb_browser_e2e_harness_v1.py`):

- Prepare Long → prepared drag → LIVE preview/validate → REAL START
- One REAL entry overlay · 3 amends (2 API + 1 pointer drag in `chart.js`)
- Stale prepared pointer-down blocked + late prepared merge stripped
- Frontend-audit route (harness) · chart price = exchange price after refresh
- Exchange stats: `place_limit=1`, `amend=3`, `cancel=0`, `create_posts=0`

`pytest tests/test_hlm_p1hegb_browser_e2e_v1.py` — **pass**.

---

## Pre-restart (read-only)

| Check | Result |
|-------|--------|
| Git HEAD (disk) | `0851a4b1` → committed `baa7d58c` before restart |
| MainPID | **2452891** |
| `/api/health` | **200** |
| Port **3001** / **3002** / **3003** | `1554351` / `1629228` / `2320855` (unchanged) |
| Open entry | `295974ba…` · `h:…:g5` · **New** · **price `0.05402`** · `updatedTime` present |
| Session gen / status | **g5** · `EXCHANGE_ACCEPTED` · no amend/submit inflight |
| Positions | long **1** · short **1** (existing hedge book) |
| `drawings.json` | **22** · SHA `e266d35b9231…` |
| Session SHA | `e69eca25fde8…` |

---

## Restart

```bash
systemctl --user restart dashboard.service
```

---

## Post-restart

| Check | Result |
|-------|--------|
| Service | **active** |
| MainPID | **2461836** |
| `:3000` listener | PID **2461836** |
| `/api/health` | **200** |
| Port **3001** / **3002** / **3003** | unchanged PIDs |
| P1HE-GB code | `hlm_entry_overlay_exclusivity_v1.py`, `frontend-audit` route in `api.py`, chart exclusivity hooks |
| Session / drawings SHA | **unchanged** vs pre-restart |
| Readonly open orders | **`price` + `updatedTime`** on live g5 order |
| Frontend-audit | Route mounted (**401** without session auth; not 404) |
| Fake transport in prod | **not** enabled |
| Timing marks | `session_persist_*` / `preview_persist_*` retained (no extra perf changes) |

---

## Performance note (unchanged)

~**1881 ms** post–price-confirm span remains dominated by session + preview persistence — documented next optimization candidate; **no** further perf code in GB.

---

## Operator (browser pending)

1. Hard refresh chart (`research_charts.js`, `hlm_hedge_manager_v1.js`, `chart.js`).
2. Confirm single draggable **REAL** entry line (no prepared duplicate under g5 pending).
3. Optional: prepared drag on stale line → local block + frontend-audit JSONL.
4. Spot-check **22** drawings + pools unchanged.

---

## Tags

- `HLM_P1HEGB_REAL_ENTRY_OVERLAY_EXCLUSIVITY_PASS`
- `HLM_P1HEGB_DEPLOYED_BROWSER_PENDING`