# PRODUCTION-REGRESSION-P2 — Pool Window 401 (read-only)

**Production:** HEAD `40ccb98a`, MainPID `2160268`, P8E restart `2026-12-03 09:38:27 CET`

## Beobachtung P1

`POST /live-charts/viewer/api/window` → **401** (09:39:20) unmittelbar nach einem **10,7 s** Window-**200**.

## Log-Nachweis Auth-Pfad

Gleiche Sekunde **09:39:20**:

1. `GET /logout` → **302**
2. Mehrere `[AUTH] Authentication failed for …` (u. a. `live-charts/viewer/api/window`)
3. `POST /live-charts/viewer/api/window` → **401**
4. Weitere 401 auf candles, bounds, ob1000, forming-bar
5. `GET /login` → **200**

`require_auth` (`app.py`): fehlende/ungültige `session_id`-Cookie → `HTTPException(401)`.

**Kein** Pool-Compute-Fehler, **kein** UnpublishedSnapshot, **kein** Batch-Reader-Ausfall in diesem 401-Fenster.

## Session vs. In-Flight

- **09:39:19:** Window **200** (langsame Build abgeschlossen — authentifiziert)
- **09:39:20:** Logout → parallele Requests ohne Session → **401**
- Einige Requests (z. B. `live-diag`) weiter **200** — vermutlich ohne `require_auth` oder race vor Cookie-Clear

Die „authentifizierte“ Session endete serverseitig durch **Logout**, nicht durch Neustart allein.

## Client (exact_origin)

`pd1_exact_origin_density_research_v1.js`:

- `fetch(API_WINDOW, { credentials: "same-origin", … })`
- Bei `!res.ok` → `throw` → `window_http_error` Trace, **kein** automatischer Auth-Retry/Session-Refresh
- `enqueuePoolWindow` serialisiert Arbeit; fehlgeschlagener Eintrag bleibt **error** bis explizites `retryErrors` (Viewport-Reload)

## Cold-Start / Sättigung (separat vom 401)

Nach Re-Login weiterhin **9–22 s** Window-Warnings; Trace `batch_active=True`, `prefill_ms~10s` auf Cold-Builds. Parallel **429** auf `/api/logs/changed`. Env Pool/Batch unverändert korrekt.

## Minimaler Wiederherstellungsvorschlag (nur Vorschlag, kein Code in P2)

1. **Auth:** Client bei 401 auf window nicht nur statischen Fehlerstate — optional Session-Reauth-Hinweis (ohne blindes Reload als einzige Maßnahme).
2. **Logout-Race:** In-Flight Window nach Logout nicht als Pool-Build-Failure werten; Retry nach gültiger Session.
3. **Cold:** Erwartetes Verhalten nach Restart (P6B); ggf. UI „building“ bis erster 200-Window-Trace.

**Gemeinsame Ursache mit Tool-Sync:** **NEIN** (Pool-401 = Session-Ende; Tool = Client-Race).