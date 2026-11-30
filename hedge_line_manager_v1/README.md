# Hedge Line Manager V1

Fachlicher Projektordner für die verbindliche HLM-V1-Spezifikation und Phasensteuerung.

**Maßgebliche Spezifikation:** [`docs/MASTER_PLAN.md`](docs/MASTER_PLAN.md) (Revision 1.1).

**Status:** Planung — keine Ausführungsfreigabe ohne ausdrückliche Nutzerfreigabe pro Phase.

**Entwicklungsrepository:** `/home/telgenbuescher/projects/spread_hlm_rebuild_dev`  
**Orders-Referenzworktree:** `/home/telgenbuescher/projects/orders_hlm_dev`

Dieser Ordner enthält **keinen** ausführbaren Handelscode. Bestehende Implementierungen verbleiben unter `dashboard/research_charts/hlm_*` bis sie im Canonical Code Audit (Phase B) erfasst sind.

## Dokumente

| Datei | Zweck |
|--------|--------|
| `docs/MASTER_PLAN.md` | Verbindlicher Master-Plan |
| `docs/PHASE_TRACKER.md` | Fortschritt Phasen A–J |
| `docs/DECISION_LOG.md` | Entscheidungen (Master-Plan nur mit Freigabe) |
| `docs/KNOWN_ISSUES.md` | Blocker und bekannte Lücken |
| `docs/CANONICAL_CODE_MAP.md` | Verweise auf kanonische Module (Audit B1/B2) |
| `docs/BYBIT_API_SPEC.md` | API-Vertrag — Index zum Master-Plan |
| `docs/ACCEPTANCE_TESTS.md` | Akzeptanzkriterien — Index zum Master-Plan |
| `reports/` | Phasen-Abschlussberichte |

## Live-Tests

Praktische Exchange-Funktionstests sind für **Bybit Live** (nicht verpflichtendes Testnet) vorgesehen. Jeder Echtgeldtest erfordert separate Freigabe (Symbol, Größe, Aktionen, Limits). **HLM-A1 führt keine Orderaktionen aus.**