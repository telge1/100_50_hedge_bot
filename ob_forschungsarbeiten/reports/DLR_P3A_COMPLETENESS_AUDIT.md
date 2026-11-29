# DLR-P3A Vollständigkeitsaudit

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
