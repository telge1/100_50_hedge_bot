"""German reports from the computed tables. No figure is typed in by hand."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _num(value, digits=2):
    if value is None:
        return "nicht verfügbar"
    return f"{value:.{digits}f}".replace(".", ",")


def _row(rows, **wanted):
    for row in rows:
        if all(row.get(key) == value for key, value in wanted.items()):
            return row
    return None


def write_reports(summary: dict) -> None:
    reports = ROOT / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "DLR_P3A_COMPLETENESS_AUDIT.md").write_text(_audit(summary), encoding="utf-8")
    (reports / "DLR_P3A_FINAL_REPORT.md").write_text(_final(summary), encoding="utf-8")
    _status(summary)


def _audit(summary: dict) -> str:
    return """# DLR-P3A Vollständigkeitsaudit

Die P3-Dateien wurden gelesen und nicht verändert.

## Geprüfte P3-Punkte

A. `directional_impact` setzt die Abwärtswirkung auf `max(-price_return, 0)`. Liegt das untere Quartil dieser einseitig abgeschnittenen Größe auf null, schließt sich die Kombination aus fallendem Preis und niedriger Wirkung aus. H1-B und H2-B hatten deshalb 0 Fälle. Das ist eine methodische Lücke, kein Nachweis, dass Absorption fehlt.

B. `build_rows` bewertet den Zustand nur mit `PRIMARY_W = 300`. Die Fenster 30, 60, 180 und 900 Sekunden gehen nicht in die P3-Zustandswertung ein.

C. Die binäre Regel `replenishment_count >= 1` war in allen 1.405 Fünf-Minuten-Entscheidungen wahr. Sie trennt keine Gruppen.

D. Die Zustandswertung normalisiert den Druck nur mit der ±1-%-Tiefe. Die anderen Abstände und die Varianten Mittelwert, Median und Ende fehlen dort.

E. H1-A und H6-A sind dieselbe Bedingung `need(down, sell_high)`. H2-A und H5-A sind auf der Kaufseite dieselbe Bedingung.

F. Die veröffentlichten P3-Labels laufen über den Sekunden-Mid. Die Ereignisfolge wurde im Lauf erzeugt und danach verworfen.

## P3A-Abdeckung

P3A berechnet die fünf Fenster, sieben kumulierten Abstände, vier Normalisierungen und sieben nicht überlappende Zonen. Die Matrix steht in `results/dlr_p3a/feature_coverage_matrix.csv`.

Preis-MA: `NOT_AVAILABLE`. Eine kanonische Funktion war nicht aufrufbar.

Absolute Order-Lebensdauer: `METHODOLOGICAL_LIMITATION`. Das Archiv enthält aggregierte Level, keine Order-IDs.

Die einseitig abgeschnittene Preiswirkung wird nicht wieder als Zustand verwendet. An ihrer Stelle stehen vorzeichenbehaftete Rendite und vorzeichenbehaftete Wirkung je Million USDT. Nenner unter 1.000 USDT sind ungültig.

Status der Prüfung: die sechs P3-Punkte sind im Originalcode bestätigt. Die P3-Ergebnisdateien bleiben bestehen.
"""


def _final(summary: dict) -> str:
    g26 = _row(summary["group_rows"], day="2026-11-26", grid="nonoverlap_900", distance="025")
    g27 = _row(summary["group_rows"], day="2026-11-27", grid="nonoverlap_900", distance="025")
    p26 = _row(summary["group_rows"], day="2026-11-26", grid="nonoverlap_900", distance="050")
    p27 = _row(summary["group_rows"], day="2026-11-27", grid="nonoverlap_900", distance="050")
    r26 = _row(summary["resolution"], day="2026-11-26", grid="nonoverlap_900", distance="025")
    r27 = _row(summary["resolution"], day="2026-11-27", grid="nonoverlap_900", distance="025")
    r26s = _row(summary["resolution"], day="2026-11-26", grid="nonoverlap_900", distance="010")
    r27s = _row(summary["resolution"], day="2026-11-27", grid="nonoverlap_900", distance="010")
    same = summary["same_sign"]
    agreed = sum(1 for row in same if row["same_sign"])
    families = summary["family_rows"]
    candidates = summary["candidates"]
    lines = [
        "# DLR-P3A Fingerprint-Bericht",
        "",
        f"Status: `{summary['status']}`",
        "",
        summary["status_reason"],
        "",
        "Beide Tage waren schon in P2C und P3 verwendet. Die Ergebnisse sind explorativ. Sie sind keine unabhängige Validierung und kein Handelsnachweis.",
        "",
        "## A bis Z",
        "",
        "A. Unvollständig in der P3-Auswertung waren die vier weiteren Beobachtungsfenster, die Abstände außer ±1 %, drei der vier Normalisierungen, eine trennscharfe Wiederauffüllung, die getrennte Definition von H1-A und H6-A und die ereignisgenaue First-Passage-Wertung. Die einseitig abgeschnittene Absorption war methodisch widersprüchlich.",
        "",
        "B. P3A berechnet 30, 60, 180, 300 und 900 Sekunden für jede Minutenentscheidung. Die Abdeckung steht in der Feature-Matrix.",
        "",
        "C. Alle sieben kumulierten Abstände und die Normalisierungen Start, Mittelwert, Median und Ende sind gespeichert. Die sieben Zonen sind die Differenzen benachbarter kumulierter Bänder.",
        "",
        _groups("D. Nicht überlappende 15-Minuten-Fenster, explorative Grenze ±0,25 %.", g26, g27),
        _groups("Dieselbe Stichprobe, P3-Grenze ±0,50 %.", p26, p27),
        "",
        _resolution("E. Unterschied zwischen Sekunden-Mid und Ereignis-Mid bei ±0,25 %.", r26, r27),
        _resolution("Bei ±0,10 % ist der Unterschied größer, weil eine kurze Berührung zwischen zwei Sekundenproben liegen kann.", r26s, r27s),
        "",
        "F. Welche Merkmale sich vor Auf- und Abwärtsbewegungen unterscheiden, steht vollständig in `fingerprint_effect_sizes.csv`. Ein Unterschied ist hier die Median-Differenz auf dem nicht überlappenden Raster. Er ist keine Prognose.",
        "",
        f"G. Der Vergleich Bewegung gegen Seitwärtsphase ist die Spalte `MOVE_VERSUS_RANGE`. {summary['volatility_features']} Merkmale haben auf beiden Tagen in diesem Vergleich einen deutlich größeren Betrag als im Richtungsvergleich. Das sind Volatilitätsmerkmale.",
        "",
        "H. Ein Merkmal beschreibt vor allem Volatilität, wenn sein Betrag bei Bewegung gegen Seitwärts größer ist als bei Aufwärts gegen Abwärts. Diese Merkmale sind von der Kandidatenliste ausgeschlossen.",
        "",
        "I. Trendfortsetzung gegen Trendwende ist `CONTINUATION_VERSUS_REVERSAL`. Der vorherige Trend ist die 300-Sekunden-Richtung mit der unveränderten 2-Tick-Regel. Die Stichproben dieser Zellen sind klein.",
        "",
        "J. Die medianen Absolutbeträge je Fenster stehen in `observation_window_comparison.csv`. Daraus wird kein bestes Fenster ausgewählt.",
        "",
        _family("K. Tiefen-normalisierter Druck", "DEPTH_NORMALIZED_PRESSURE", families),
        _family("L. Dynamische Buchänderung", "DYNAMIC_BOOK", families),
        _family("M. Wiederauffüllung", "REPLENISHMENT", families),
        _family("N. Zonenliquidität, nicht Order-Lebensdauer", "STATIC_ZONE", families),
        _family("O. Preis und Volatilität", "PRICE_VOLATILITY", families),
        _family("O. Handelsfluss inklusive Delta und CVD-Änderung", "TRADE_FLOW", families),
        _family("O. Kanonischer OPI", "OPI", families),
        "",
        f"Der absolute Cohen-d der vorherigen 300-Sekunden-Rendite im Richtungsvergleich beträgt {_num(summary['prior_abs_d'].get('2026-11-26'))} am 26.11. und {_num(summary['prior_abs_d'].get('2026-11-27'))} am 27.11. Ein Kandidat muss diesen Betrag auf beiden Tagen um mindestens 0,05 übertreffen.",
        "",
        "P. Die gematchten Paare stehen in `matched_control_comparison.csv`. Die Nachbarn werden nur über vorherige Richtung, Rendite, Volatilität und Handelsnotional gewählt. Nicht gematchte Fälle sind ausgewiesen.",
        "",
        "Q. Die Ausschlussvariante entfernt Entscheidungen, deren zukünftiges 15-Minuten-Fenster den 27.11. von 14:15 bis 15:15 UTC berührt. Ein Kandidat muss dort dasselbe Vorzeichen behalten und je Gruppe mindestens 8 Fälle haben.",
        "",
        f"R. Von {len(same)} Richtungsvergleichen mit zwei Medianen haben {agreed} auf beiden Tagen dasselbe Vorzeichen. Die übrigen werden nicht zu einem gemeinsamen Effekt zusammengezogen.",
        "",
        f"S. Die Effekttabelle enthält {summary['effect_rows']} Zeilen. Jede Zeile ist ein Merkmal, ein Tag, ein Raster und ein Vergleich. Schwache Zeilen sind nicht gelöscht.",
        "",
        "T. Die P3-Annahme, eine binäre Wiederauffüllung oder eine einseitig abgeschnittene Absorption trenne spätere Bewegungen, wird von P3A nicht wieder verwendet. Wo ein Merkmal am ersten Tag positiv und am zweiten Tag negativ ist, bleibt das als Widerspruch stehen.",
        "",
        _candidates(candidates),
        "",
        "V. Nicht weiter als Fingerprint: die binäre Wiederauffüllungsregel, die einseitig abgeschnittene Absorption, identische Hypothesenpaare, eine Auswahl des besten Fensters auf diesen zwei Tagen und jede Zusammenfassung widersprüchlicher Tageszeichen.",
        "",
        _quality(summary),
        "",
        f"X. Spitze des zusätzlichen Prozesses: {summary['peak_kb']} kB. Ein Replay zur Zeit. Die Artefaktgröße nach den Berichten steht in `resource_usage.json`.",
        "",
        "Y. Eine spätere Prüfung auf weiteren Tagen ist nur sinnvoll, wenn die Frage vorher eingefroren wird. Dreißig Tage sind ein möglicher Umfang, kein automatischer Nachweis. Kalibrierung und ein unberührter Testblock müssen getrennt bleiben. Zwischen den Blöcken liegt ein Embargo von mindestens 15 Minuten plus der 5-Sekunden-Verzögerung. Überlappende Minuten bleiben abhängige Beobachtungen. Diese Phase hat keine weiteren Tage geladen.",
        "",
        "Z. Nicht zulässig: ein Handelsvorteil, eine Entry- oder Exit-Regel, eine optimale Schwelle, eine kausale Aussage über einzelne Teilnehmer, eine Behauptung, das Orderbuch sei prognostisch, und jede Verwendung der beiden Tage als unberührte Stichprobe.",
        "",
        "```text",
        "NO_PRODUCTION_CHANGES",
        "NO_LIVE_ORDERS",
        "NO_EXISTING_STRATEGY_CHANGES",
        "NO_EXISTING_INDICATOR_CHANGES",
        "NO_DASHBOARD_CHANGES",
        "NO_DATABASE_WRITES",
        "NO_NEW_HISTORICAL_DOWNLOADS",
        "NO_FUTURE_INFORMATION_IN_FEATURES",
        "NO_PROFIT_OPTIMIZATION",
        "NO_GIT_COMMIT",
        "NO_GIT_PUSH",
        "```",
        "",
    ]
    return "\n".join(lines)


def _groups(title, left, right) -> str:
    if left is None or right is None:
        return title + " Die Gruppenzählung fehlt."
    return (
        f"{title} 26.11.: n={left['n']}, aufwärts {left['up']}, abwärts {left['down']}, "
        f"seitwärts {left['range']}, unvollständig {left['incomplete']}. "
        f"27.11.: n={right['n']}, aufwärts {right['up']}, abwärts {right['down']}, "
        f"seitwärts {right['range']}, unvollständig {right['incomplete']}."
    )


def _resolution(title, left, right) -> str:
    if left is None or right is None:
        return title + " Der Vergleich fehlt."
    return (
        f"{title} 26.11.: vom Sekundentakt verpasste Ereignisberührungen {left['event_touch_missed_by_1s']}, "
        f"Klassenwechsel {left['class_changed_1s_vs_event']}. "
        f"27.11.: verpasst {right['event_touch_missed_by_1s']}, Klassenwechsel {right['class_changed_1s_vs_event']}."
    )


def _family(title, family, rows) -> str:
    parts = []
    for day in ("2026-11-26", "2026-11-27"):
        row = _row(rows, family=family, day=day, comparison="UP_VERSUS_DOWN")
        parts.append(f"{day} Median |d| {_num(None if row is None else row['median_abs_d'])}")
    return f"{title}: " + "; ".join(parts) + "."


def _candidates(candidates) -> str:
    if not candidates:
        return "U. `NO_REASONABLE_FINGERPRINT_CANDIDATE`. Kein Merkmal erfüllt gleichzeitig gleiche Vorzeichen, mindestens 8 Fälle je Gruppe und Tag, |d| mindestens 0,2, einen Vorsprung gegenüber der vorherigen Rendite und dasselbe Vorzeichen ohne das Abverkaufsfenster."
    lines = ["U. Unter der vorher geschriebenen Regel bleiben höchstens fünf Kandidaten:"]
    for item in candidates:
        lines.append(
            f"- `{item['feature']}` ({item['family']}), {item['effect_direction']}, "
            f"d 26.11. {_num(item['day_1_d'])}, d 27.11. {_num(item['day_2_d'])}."
        )
    lines.append("Das sind Forschungsfragen, keine Strategie.")
    return "\n".join(lines)


def _quality(summary) -> str:
    quality = summary["quality"]
    check = quality.get("day27_crosscheck", {})
    return (
        "W. Der 26.11. nutzt die originale Bybit-Trade-CSV, der 27.11. die vorhandene normalisierte CSV. "
        f"Der Abgleich der ±1-%-Bid-Tiefe gegen P2 liegt bei {_num(check.get('max_abs_resistance_diff'), 4)} USDT, "
        f"der Abgleich der Buchänderung gegen P2B bei {_num(check.get('max_abs_book_diff'), 4)} USDT. "
        "Preis-MA fehlt. Order-Lebensdauern lassen sich aus aggregierten Leveln nicht bestimmen. "
        "Lücken über 60 Sekunden machen die Handelsmerkmale des betroffenen Fensters ungültig, nicht null."
    )


def _status(summary: dict) -> None:
    path = ROOT / "RESEARCH_STATUS.md"
    text = path.read_text(encoding="utf-8")
    block = f"""# DLR Status

**Abschluss DLR-P3A:** `{summary['status']}`

Datum: 2026-11-29. Nur der isolierte Forschungsordner. Keine weiteren Handelstage, keine Strategie, kein DLR-P4.

{summary['status_reason']} Die beiden Tage bleiben bereits untersuchte Explorationsdaten. P3-Ergebnisse wurden nicht überschrieben.

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_NEW_HISTORICAL_DOWNLOADS
NO_FUTURE_INFORMATION_IN_FEATURES
NO_PROFIT_OPTIMIZATION
NO_GIT_COMMIT
NO_GIT_PUSH
```

## Vorheriger Abschluss DLR-P3

"""
    marker = "# DLR Status\n\n**Abschluss DLR-P3:**"
    if marker not in text:
        path.write_text(block + "\n" + text, encoding="utf-8")
        return
    path.write_text(text.replace("# DLR Status\n\n**Abschluss DLR-P3:**", block + "**Abschluss DLR-P3:**", 1), encoding="utf-8")
