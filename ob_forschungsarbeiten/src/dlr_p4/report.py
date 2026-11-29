"""Reports from measured pipeline results."""

from __future__ import annotations

from pathlib import Path

from src.dlr_p4.io_util import atomic_write_text


def _n(value, digits=3):
    if value is None:
        return "nicht verfügbar"
    return f"{float(value):.{digits}f}".replace(".", ",")


def write_archive(path: Path, rows: list[dict], total_bytes: int) -> None:
    missing = [row["date"] for row in rows if row["availability_status"] != "AVAILABLE"]
    lines = [
        "# DLR-P4A Archivprüfung",
        "",
        "Geprüft wurden nur HTTP-HEAD-Metadaten. Kein Validierungsarchiv wurde in diesem Schritt heruntergeladen.",
        "",
        f"Tage: {len(rows)}. Nicht verfügbar: {len(missing)}.",
        f"Geschätztes neues Downloadvolumen aus Content-Length: {total_bytes} Bytes.",
        "",
        "Die Tage 2026-10-27 bis 2026-11-25 kamen im P0/P1-Listing des öffentlichen Orderbuchverzeichnisses vor. Eine DLR-Feature- oder Outcome-Studie dieser Tage liegt nicht vor.",
        "",
        "Orderbook: `https://quote-saver.bycsi.com/orderbook/linear/DOGEUSDT/{date}_DOGEUSDT_ob200.data.zip`.",
        "Trades: `https://public.bybit.com/trading/DOGEUSDT/DOGEUSDT{date}.csv.gz`, dasselbe Format wie der originale 26.11.",
        "",
    ]
    if missing:
        lines.append("Fehlende Tage: " + ", ".join(missing))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_benchmark(path: Path, row: dict, passed: bool, estimate: dict) -> None:
    text = f"""# DLR-P4B Benchmark

Status: `{"DLR_P4B_BENCHMARK_PASS" if passed else "DLR_P4B_BENCHMARK_BLOCKED"}`

Tag: {row.get("date")}.

Download: {_n(row.get("download_seconds"), 1)} Sekunden. Orderbook {row.get("orderbook_bytes")} Bytes. Trades {row.get("trade_bytes")} Bytes.

Replay: {_n(row.get("replay_seconds"), 1)} Sekunden. Features und Labels: {_n(row.get("feature_seconds"), 1)} Sekunden.

Gesamt: {_n(row.get("total_seconds"), 1)} Sekunden. Peak RSS {row.get("peak_rss_bytes")} Bytes.

Gültige Sekunden: {row.get("valid_seconds")}. Gekreuzte Bücher: {row.get("crossed_books")}. Identitätsbrüche: {row.get("identity_breaks")}. Trades: {row.get("trade_rows")}. Duplikate: {row.get("duplicate_trade_ids")}.

Hochrechnung aus diesem einen gemessenen Tag auf 30 Tage: etwa {_n(estimate.get("seconds"), 0)} Sekunden, Download {estimate.get("download_bytes")} Bytes, Platte {estimate.get("disk_bytes")} Bytes. Das ist die Messung mal der restlichen Tage, keine unabhängige zweite Messung.
"""
    path.write_text(text, encoding="utf-8")


def write_final(path: Path, summary: dict) -> None:
    metrics = {row["model"]: row for row in summary.get("validation_metrics", [])}
    incremental = summary.get("incremental", {})
    lines = [
        "# DLR-P4 Abschluss",
        "",
        f"Technischer Status: `{summary.get('technical_status')}`",
        "",
        f"Bewegungsprognose: `{summary.get('forecast_status')}`",
        "",
        f"Orderbook-Zusatznutzen: `{summary.get('orderbook_status')}`",
        "",
        "Die zehn Kalibrierungstage und die zwanzig Validierungstage sind ein retrospektiver Holdout. Die Validierung liegt zeitlich nach der Kalibrierung und vor den bereits untersuchten Tagen 26.11. und 27.11. Das ist keine prospektive Live-Prüfung.",
        "",
        "## A bis Z",
        "",
        f"A. Verfügbare zusätzliche Tage laut HEAD: {summary.get('days_available')} von {summary.get('days_requested')}.",
        f"B. Heruntergeladene Bytes: {summary.get('download_bytes')}.",
        f"C. Verstrichene Sekunden der Pipeline: {_n(summary.get('elapsed_seconds'), 0)}.",
        f"D. Datenqualität: {summary.get('quality_note')}",
        f"E. Beobachtete 15-Minuten-Rate für ±0,25 % in der Validierung: {_n(summary.get('validation_base_rate'))}.",
        f"F. Brier M0 {_n(metrics.get('M0', {}).get('brier_score'))}, Brier M3 {_n(metrics.get('M3', {}).get('brier_score'))}. Ein niedrigerer Wert ist besser. Das Unsicherheitsintervall für M0 minus M3 schließt null ein: {summary.get('m0_interval_includes_zero')}.",
        f"G. M1 Brier {_n(metrics.get('M1', {}).get('brier_score'))}, ROC-AUC {_n(metrics.get('M1', {}).get('roc_auc'))}.",
        f"H. M2 Brier {_n(metrics.get('M2', {}).get('brier_score'))} gegenüber M1 {_n(metrics.get('M1', {}).get('brier_score'))}.",
        f"I. M3 Brier {_n(metrics.get('M3', {}).get('brier_score'))} gegenüber M2 {_n(metrics.get('M2', {}).get('brier_score'))}.",
        "J. Verfügbar ist `canonical_opi_15m` über `compute_opi_metrics` auf dem 15-Minuten-Fenster. `canonical_opi_5m` ist `NOT_AVAILABLE`, weil der kanonische Loader nur 15, 30 und 60 Minuten baut. Ein ATR wurde nicht gefunden und nicht neu geschrieben.",
        f"K. M4 Brier {_n(metrics.get('M4', {}).get('brier_score'))} auf derselben Stichprobe wie M3.",
        f"L. Absoluter Brier-Unterschied M3 minus M4: {_n(incremental.get('absolute_brier'), 4)}. Relativ: {_n(incremental.get('relative_brier'), 4)}.",
        f"M. Validierungstage mit positivem M4-Unterschied: {summary.get('positive_days')} von {summary.get('validation_days_scored')}.",
        f"N. 95-%-Day-Cluster-Intervall der Brier-Differenz M3 minus M4: {_n(incremental.get('brier_low'), 4)} bis {_n(incremental.get('brier_high'), 4)}. Enthält null: {incremental.get('brier_includes_zero')}. Iterationen: {summary.get('bootstrap_iterations')}.",
        f"O. Gruppenunterschied HIGH minus LOW für ±0,25 %, M4: {_n(summary.get('high_minus_low_025'))}.",
        f"P. HIGH, M4: ±0,25 % {_n(summary.get('high_025'))}, ±0,50 % {_n(summary.get('high_050'))}, ±0,75 % {_n(summary.get('high_075'))}, ±1,00 % {_n(summary.get('high_100'))}. n={summary.get('high_n')}.",
        f"Q. LOW, M4: ±0,25 % {_n(summary.get('low_025'))}, ±0,50 % {_n(summary.get('low_050'))}, ±0,75 % {_n(summary.get('low_075'))}, ±1,00 % {_n(summary.get('low_100'))}. n={summary.get('low_n')}.",
        f"R. Unter HIGH, M4, Anteil zuerst oben {_n(summary.get('high_upper'))}, zuerst unten {_n(summary.get('high_lower'))}. Die beiden Richtungen bleiben getrennt ausgewiesen.",
        f"S. Validierungsfenster mit hoher M4-Wahrscheinlichkeit und ohne ±0,25 %-Bewegung: {summary.get('false_high_count')}. Fenster mit niedriger Wahrscheinlichkeit und mit Bewegung: {summary.get('missed_move_count')}.",
        f"T. Sekundäre Richtung: {summary.get('direction_note')}",
        f"U. Der Orderbook-Zusatz ist mit `{summary.get('orderbook_status')}` bewertet. Die 2-%-Grenze war vorher festgelegt und ist kein Profitnachweis.",
        f"V. {summary.get('simpler_source_note')}",
        "W. Für eine spätere Poolfrage ist nur die beobachtete Häufigkeit von 0,25 %, 0,50 %, 0,75 % und 1,00 % innerhalb der eingefrorenen Aktivitätsgruppen verwendbar. Eine hohe Bewegungswahrscheinlichkeit ist keine Richtung und keine Take-Profit-Regel.",
        "X. Zwanzig Validierungstage, gebündelt im Day-Cluster-Bootstrap. Auch nicht überlappende 15-Minuten-Fenster sind nicht unabhängig. Die beiden Entwicklungstage sind nicht Teil dieser Prüfung.",
        "Y. Nicht zulässig: ein Handelsvorteil, eine Entry-Regel, eine Poolzuordnung, eine Behauptung über Live-Latenz und eine Aussage, die nur auf den zwei alten Entwicklungstagen beruht.",
        f"Z. {summary.get('next_step')}",
        "",
        "```text",
        "NO_PRODUCTION_CHANGES",
        "NO_LIVE_ORDERS",
        "NO_EXISTING_STRATEGY_CHANGES",
        "NO_EXISTING_INDICATOR_CHANGES",
        "NO_DASHBOARD_CHANGES",
        "NO_DATABASE_WRITES",
        "NO_VALIDATION_DATA_IN_CALIBRATION",
        "NO_VALIDATION_PARAMETER_OPTIMIZATION",
        "NO_FUTURE_INFORMATION_IN_FEATURES",
        "NO_PROFIT_OPTIMIZATION",
        "NO_EXISTING_WORKER_INTERRUPTION",
        "NO_DUPLICATE_DLR_REPLAY_WORKERS",
        "NO_GIT_COMMIT",
        "NO_GIT_PUSH",
        "```",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def update_research_status(root: Path, block: str) -> None:
    path = root / "RESEARCH_STATUS.md"
    start, end = "<!-- DLR-P4-START -->", "<!-- DLR-P4-END -->"
    piece = f"{start}\n{block.strip()}\n{end}\n"
    text = path.read_text(encoding="utf-8") if path.exists() else "# DLR Status\n"
    if start in text and end in text:
        pre, rest = text.split(start, 1)
        _, post = rest.split(end, 1)
        text = pre + piece + post.lstrip("\n")
    else:
        text = piece + "\n" + text
    atomic_write_text(path, text)
