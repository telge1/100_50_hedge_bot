"""Detached DLR-P4 worker. One replay at a time. No production imports are modified."""

from __future__ import annotations

import csv
import fcntl
import gc
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "backtester" / "short" / "dashboard"))

import numpy as np

from src.dlr_p3.series import load_trade_tape
from src.dlr_p3a.analyze import cvd_line, decisions
from src.dlr_p3a.pass_day import stream
from src.dlr_p4.archives import download, inventory_row, url_for
from src.dlr_p4.charts import (
    chart_base_rates,
    chart_calibration,
    chart_examples,
    chart_excursions,
    chart_groups,
    chart_incremental,
    chart_models,
    chart_resources,
)
from src.dlr_p4.features import audit_trades, feature_row
from src.dlr_p4.io_util import atomic_write_json, atomic_write_text, read_json, rss_bytes, sha256_bytes, sha256_file, tree_bytes, write_table, read_table
from src.dlr_p4.models import (
    activity_group,
    apply_frozen,
    calibration_curve,
    fit_logistic,
    leave_one_day,
    metric_block,
    model_features,
    paired_bootstrap,
    predict,
    prepare,
    thresholds,
)
from src.dlr_p4.outcomes import crosses_midnight, label_row, primary_grid
from src.dlr_p4.report import update_research_status, write_archive, write_benchmark, write_final

CONFIG_PATH = ROOT / "configs" / "dlr_p4_research_config.json"
STATE_PATH = ROOT / "state" / "dlr_p4" / "pipeline_state.json"
LOCK_PATH = ROOT / "state" / "dlr_p4" / "pipeline.lock"
PID_PATH = ROOT / "state" / "dlr_p4" / "pipeline.pid"
DAY_DIR = ROOT / "state" / "dlr_p4" / "days"
RESULT_DIR = ROOT / "results" / "dlr_p4"
CHART_DIR = ROOT / "charts" / "dlr_p4"
REPORT_DIR = ROOT / "reports"
RAW_BOOK = ROOT / "data" / "raw" / "dlr_p4" / "orderbook"
RAW_TRADE = ROOT / "data" / "raw" / "dlr_p4" / "trades"
FROZEN_PATH = ROOT / "configs" / "dlr_p4_frozen_validation_config.json"
FREEZE_AUDIT = RESULT_DIR / "freeze_audit.json"

LOCK = threading.RLock()
STOP = threading.Event()
STATE: dict = {}
CONFIG: dict = {}
DOWNLOADS = {"bytes": 0}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save_state() -> None:
    with LOCK:
        atomic_write_json(STATE_PATH, STATE)


def mem_available() -> int:
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    return 0


def child_rss() -> int:
    total = rss_bytes()
    parent = os.getpid()
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == parent:
            continue
        try:
            text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
            ppid = int(text.rsplit(")", 1)[1].split()[1])
            if ppid != parent:
                continue
            for line in Path(f"/proc/{pid}/status").read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    total += int(line.split()[1]) * 1024
        except (OSError, IndexError, ValueError):
            continue
    return total


def log_beat() -> None:
    remaining = STATE.get("estimated_remaining_seconds")
    remaining_text = "ESTIMATED_RUNTIME_PENDING_BENCHMARK" if remaining is None else str(int(remaining))
    print(
        f"{utc_now()} phase={STATE.get('current_phase')} date={STATE.get('current_date')} "
        f"step={STATE.get('current_step')} cal={STATE.get('calibration_days_completed')}/10 "
        f"val={STATE.get('validation_days_completed')}/20 "
        f"done={STATE.get('calibration_days_completed', 0) + STATE.get('validation_days_completed', 0)}/30 "
        f"download={STATE.get('download_bytes_total')} rss={STATE.get('current_rss_bytes')} "
        f"peak={STATE.get('peak_rss_bytes')} elapsed={STATE.get('elapsed_seconds')} "
        f"remaining={remaining_text} errors={STATE.get('error_count')}",
        flush=True,
    )


def refresh_runtime() -> None:
    started = datetime.strptime(STATE["started_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    STATE["elapsed_seconds"] = int((datetime.now(timezone.utc) - started).total_seconds())
    STATE["current_rss_bytes"] = child_rss()
    STATE["peak_rss_bytes"] = max(int(STATE.get("peak_rss_bytes") or 0), int(STATE["current_rss_bytes"]))
    STATE["download_bytes_total"] = int(DOWNLOADS["bytes"])
    durations = []
    for path in DAY_DIR.glob("*.json"):
        row = read_json(path)
        if row.get("status") == "DAY_COMPLETE" and row.get("total_seconds") is not None:
            durations.append(float(row["total_seconds"]))
    done = len(durations)
    if done == 0:
        STATE["estimated_remaining_seconds"] = None
    else:
        left = 30 - done
        STATE["estimated_remaining_seconds"] = int(float(np.mean(durations)) * left)
    STATE["last_heartbeat_utc"] = utc_now()


def heartbeat() -> None:
    while not STOP.is_set():
        with LOCK:
            refresh_runtime()
        if mem_available() < 512 * 1024 * 1024:
            with LOCK:
                STATE["pipeline_status"] = "PAUSED_RESOURCE_LIMIT"
                STATE["last_error"] = "MemAvailable below 512 MiB"
                STATE["error_count"] = int(STATE.get("error_count") or 0) + 1
            save_state()
            log_beat()
            os.kill(os.getpid(), signal.SIGTERM)
            return
        save_state()
        log_beat()
        if STOP.wait(20):
            return


def on_term(signum, frame) -> None:
    with LOCK:
        if STATE.get("pipeline_status") != "PAUSED_RESOURCE_LIMIT":
            STATE["pipeline_status"] = "INTERRUPTED"
        STATE["last_heartbeat_utc"] = utc_now()
    save_state()
    raise SystemExit(0)


def book_path(day: str) -> Path:
    return RAW_BOOK / f"DOGEUSDT_{day}_ob200.data.zip"


def trade_path(day: str) -> Path:
    return RAW_TRADE / f"DOGEUSDT{day}.csv.gz"


def feature_path(day: str) -> Path:
    return RESULT_DIR / "days" / f"{day}_features.parquet"


def label_path(day: str) -> Path:
    return RESULT_DIR / "days" / f"{day}_labels.parquet"


def day_state_path(day: str) -> Path:
    return DAY_DIR / f"{day}.json"


def reusable(saved: dict, config_hash: str, features: Path | None = None, labels: Path | None = None) -> bool:
    if saved.get("status") != "DAY_COMPLETE":
        return False
    if saved.get("config_sha256") != config_hash:
        return False
    features = feature_path(saved["date"]) if features is None else features
    labels = label_path(saved["date"]) if labels is None else labels
    if not features.is_file() or not labels.is_file():
        return False
    if sha256_file(features) != saved.get("features_sha256"):
        return False
    if sha256_file(labels) != saved.get("labels_sha256"):
        return False
    for kind in ("orderbook", "trades"):
        path = Path(saved[f"{kind}_path"])
        if not path.is_file() or sha256_file(path) != saved.get(f"{kind}_sha256"):
            return False
    return True


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fields})
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def disk_used() -> int:
    return tree_bytes(RAW_BOOK) + tree_bytes(RAW_TRADE) + tree_bytes(RESULT_DIR) + tree_bytes(CHART_DIR)


def halt(status: str, technical: str, message: str) -> None:
    with LOCK:
        STATE["pipeline_status"] = status
        STATE["last_error"] = message
        STATE["error_count"] = int(STATE.get("error_count") or 0) + 1
        STATE["technical_status"] = technical
        refresh_runtime()
    save_state()
    log_beat()
    update_research_status(ROOT, f"**DLR-P4:** `{technical}`\n\n{message}\n")
    raise SystemExit(2)


def preflight() -> None:
    notes = []
    for command in (["free", "-h"], ["df", "-h", "/"], ["uptime"]):
        notes.append("$ " + " ".join(command))
        result = subprocess.run(command, text=True, capture_output=True)
        notes.append(result.stdout)
        if result.returncode != 0:
            notes.append(result.stderr)
    listing = subprocess.check_output(["ps", "aux", "--sort=-%mem"], text=True, errors="replace")
    kept = []
    for line in listing.splitlines():
        if any(token in line for token in ("mc8a_btc", "clickhouse", "collector", "spread_recovery", "run_pipeline", "PD1", "pd1")):
            kept.append(line)
    notes.append("filtered processes:\n" + "\n".join(kept))
    atomic_write_text(ROOT / "logs" / "dlr_p4" / "preflight.txt", "\n".join(notes) + "\n")
    STATE["preflight_at_utc"] = utc_now()


def audit() -> list[dict]:
    STATE["current_phase"] = "P4A_ARCHIVE_AUDIT"
    STATE["pipeline_status"] = "ARCHIVE_AUDIT_RUNNING"
    STATE["current_step"] = "HEAD"
    save_state()
    rows = []
    for role, days in (("calibration", CONFIG["calibration_days"]), ("validation", CONFIG["validation_days"])):
        for day in days:
            STATE["current_date"] = day
            save_state()
            row = inventory_row(
                day,
                role,
                url_for(CONFIG["urls"]["orderbook"], day),
                url_for(CONFIG["urls"]["trades"], day),
                book_path(day),
                trade_path(day),
            )
            rows.append(row)
            print(f"HEAD {day} {row['availability_status']} book={row['orderbook_archive_size']} trade={row['public_trade_archive_size']}", flush=True)
    write_csv(RESULT_DIR / "archive_availability.csv", rows)
    known = [row["estimated_download_bytes"] for row in rows if row["orderbook_archive_size"] and row["public_trade_archive_size"]]
    unknown = [row["date"] for row in rows if row["orderbook_archive_size"] is None or row["public_trade_archive_size"] is None]
    payload = {
        "rows": rows,
        "estimated_new_download_bytes": int(sum(row["estimated_download_bytes"] for row in rows)),
        "days_with_unknown_size": unknown,
        "limit_download_bytes": CONFIG["limits"]["download_bytes"],
        "known_complete_days": len(known),
    }
    atomic_write_json(RESULT_DIR / "archive_inventory.json", payload)
    write_archive(REPORT_DIR / "DLR_P4A_ARCHIVE_AUDIT.md", rows, payload["estimated_new_download_bytes"])
    missing = [row["date"] for row in rows if row["availability_status"] != "AVAILABLE"]
    if missing:
        halt("BLOCKED", "DLR_P4_ARCHIVE_AVAILABILITY_BLOCKED", "Fehlende Archive: " + ", ".join(missing))
    if payload["estimated_new_download_bytes"] > CONFIG["limits"]["download_bytes"]:
        halt("BLOCKED", "DLR_P4_ARCHIVE_AVAILABILITY_BLOCKED", "Geschätztes Downloadvolumen liegt über 3 GiB.")
    return rows


def selected_times() -> list[int]:
    return [int(t) for t in decisions() if not crosses_midnight(int(t), 5, 1800)]


def process_day(day: str, role: str) -> dict:
    config_hash = STATE["config_sha256"]
    existing = read_json(day_state_path(day)) if day_state_path(day).is_file() else None
    if existing and reusable(existing, config_hash):
        print(f"skip complete {day}", flush=True)
        return existing
    if disk_used() > CONFIG["limits"]["disk_bytes"]:
        halt("PAUSED_RESOURCE_LIMIT", "DLR_P4_RESOURCE_LIMIT_REACHED", "Festplattengrenze erreicht.")
    started = time.perf_counter()
    record = {
        "date": day,
        "role": role,
        "status": "DOWNLOADING",
        "config_sha256": config_hash,
        "last_step": "DOWNLOADING",
    }
    atomic_write_json(day_state_path(day), record)
    STATE["current_date"] = day
    STATE["current_step"] = "DOWNLOADING"
    save_state()
    book = download(url_for(CONFIG["urls"]["orderbook"], day), book_path(day), DOWNLOADS, CONFIG["limits"]["download_bytes"], CONFIG["limits"]["download_retries"])
    trade = download(url_for(CONFIG["urls"]["trades"], day), trade_path(day), DOWNLOADS, CONFIG["limits"]["download_bytes"], CONFIG["limits"]["download_retries"])
    download_s = time.perf_counter() - started
    record.update({
        "status": "DOWNLOADED",
        "orderbook_path": book["path"],
        "orderbook_sha256": book["sha256"],
        "orderbook_bytes": book["bytes"],
        "trades_path": trade["path"],
        "trades_sha256": trade["sha256"],
        "trade_bytes": trade["bytes"],
        "download_seconds": download_s,
    })
    atomic_write_json(day_state_path(day), record)
    trade_audit = audit_trades(trade["path"])
    record["trade_rows"] = trade_audit["rows"]
    record["duplicate_trade_ids"] = trade_audit["duplicate_trade_ids"]
    record["trade_symbols"] = trade_audit["symbols"]
    record["trade_sides"] = trade_audit["sides"]
    if trade_audit["symbols"].get("DOGEUSDT", 0) != trade_audit["rows"] or "Buy" not in trade_audit["sides"] or "Sell" not in trade_audit["sides"]:
        record["status"] = "FAILED"
        record["error"] = "trade archive failed the symbol or side check"
        atomic_write_json(day_state_path(day), record)
        halt("BLOCKED", "DLR_P4_BENCHMARK_BLOCKED" if day == CONFIG["benchmark_day"] else "DLR_P4_INCOMPLETE", record["error"] + f" ({day})")
    record["status"] = "DATA_VERIFIED"
    record["last_step"] = "DATA_VERIFIED"
    atomic_write_json(day_state_path(day), record)
    day0 = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    day0_ms = int(day0.timestamp() * 1000)
    STATE["current_step"] = "REPLAY_RUNNING"
    record["status"] = "REPLAY_RUNNING"
    atomic_write_json(day_state_path(day), record)
    save_state()
    replay_started = time.perf_counter()
    series = stream(book["path"], day0_ms, CONFIG["limits"]["rss_hard_kib"])
    replay_s = time.perf_counter() - replay_started
    trades = load_trade_tape(trade["path"], day0_ms, gzip_file=True)
    trades.pop("sparse", None)
    stats = series["stats"]
    record.update({
        "status": "REPLAY_COMPLETE",
        "replay_seconds": replay_s,
        "snapshot_count": stats.snapshots_applied,
        "delta_count": stats.deltas_applied,
        "valid_seconds": series["valid_seconds"],
        "missing_seconds": 86400 - series["valid_seconds"],
        "crossed_books": stats.crossed_books,
        "identity_breaks": series["identity_breaks"],
        "u_jump": stats.u_jump,
        "sequence_gaps": stats.sequence_gaps,
        "trade_gaps": len(trades["gaps"]),
        "events_seen": series["events_seen"],
    })
    atomic_write_json(day_state_path(day), record)
    quality = CONFIG["quality_bar"]
    if series["valid_seconds"] < quality["minimum_valid_seconds"] or stats.crossed_books > quality["maximum_crossed_books"] or series["identity_breaks"] > quality["maximum_identity_breaks"]:
        record["status"] = "FAILED"
        record["error"] = "quality bar failed"
        atomic_write_json(day_state_path(day), record)
        halt("BLOCKED", "DLR_P4_BENCHMARK_BLOCKED" if day == CONFIG["benchmark_day"] else "DLR_P4_INCOMPLETE", f"Qualitätsgrenze nicht erreicht: {day}")
    times = selected_times()
    cvd, segment = cvd_line(trades["buy"], trades["sell"], trades["gaps"], int(day0.timestamp()))
    feature_started = time.perf_counter()
    features = [feature_row(series, trades, cvd, segment, t) for t in times]
    feature_s = time.perf_counter() - feature_started
    label_started = time.perf_counter()
    labels = [label_row(series, trades, t) for t in times]
    label_s = time.perf_counter() - label_started
    write_table(feature_path(day), features)
    write_table(label_path(day), labels)
    record.update({
        "status": "DAY_COMPLETE",
        "last_step": "DAY_COMPLETE",
        "feature_seconds": feature_s,
        "label_seconds": label_s,
        "feature_rows": len(features),
        "label_rows": len(labels),
        "features_sha256": sha256_file(feature_path(day)),
        "labels_sha256": sha256_file(label_path(day)),
        "total_seconds": time.perf_counter() - started,
        "peak_rss_bytes": max(child_rss(), int(series["peak_kb"]) * 1024),
        "artifact_bytes": feature_path(day).stat().st_size + label_path(day).stat().st_size,
    })
    atomic_write_json(day_state_path(day), record)
    del series, trades, features, labels, cvd, segment
    gc.collect()
    STATE["peak_rss_bytes"] = max(int(STATE.get("peak_rss_bytes") or 0), int(record["peak_rss_bytes"]))
    save_state()
    publish_daily()
    return record


def publish_daily() -> None:
    rows = [read_json(path) for path in sorted(DAY_DIR.glob("*.json"))]
    write_csv(RESULT_DIR / "daily_processing_status.csv", rows)
    quality_keys = (
        "date", "role", "status", "valid_seconds", "missing_seconds", "crossed_books",
        "identity_breaks", "u_jump", "sequence_gaps", "trade_gaps", "duplicate_trade_ids", "trade_rows",
    )
    resource_keys = (
        "date", "role", "download_seconds", "replay_seconds", "feature_seconds", "label_seconds",
        "total_seconds", "orderbook_bytes", "trade_bytes", "peak_rss_bytes", "artifact_bytes",
    )
    write_csv(RESULT_DIR / "daily_data_quality.csv", [{key: row.get(key) for key in quality_keys} for row in rows])
    write_csv(RESULT_DIR / "daily_resource_usage.csv", [{key: row.get(key) for key in resource_keys} for row in rows])


def count_complete(role: str) -> int:
    total = 0
    for day in CONFIG[f"{role}_days"]:
        path = day_state_path(day)
        if path.is_file() and reusable(read_json(path), STATE["config_sha256"]):
            total += 1
    return total


def benchmark_gate(record: dict, inventory: list[dict]) -> None:
    passed = record.get("status") == "DAY_COMPLETE" and record.get("feature_rows", 0) > 0
    archive_bytes = 0
    for row in inventory:
        if row["orderbook_archive_size"] and row["public_trade_archive_size"]:
            archive_bytes += row["orderbook_archive_size"] + row["public_trade_archive_size"]
    estimate = {
        "seconds": float(record.get("total_seconds") or 0) * 30,
        "download_bytes": archive_bytes,
        "disk_bytes": archive_bytes + int(record.get("artifact_bytes") or 0) * 30,
    }
    write_benchmark(REPORT_DIR / "DLR_P4B_BENCHMARK_REPORT.md", record, passed, estimate)
    atomic_write_json(RESULT_DIR / "benchmark_resource_usage.json", {"day": record, "estimate": estimate, "passed": passed})
    if not passed:
        halt("BLOCKED", "DLR_P4_BENCHMARK_BLOCKED", "Benchmarktag ist nicht verwertbar.")
    if estimate["download_bytes"] > CONFIG["limits"]["download_bytes"] or estimate["disk_bytes"] > CONFIG["limits"]["disk_bytes"]:
        halt("BLOCKED", "DLR_P4_BENCHMARK_BLOCKED", "Hochgerechneter Bedarf liegt über der Grenze.")
    if int(record.get("peak_rss_bytes") or 0) > CONFIG["limits"]["rss_hard_kib"] * 1024:
        halt("BLOCKED", "DLR_P4_BENCHMARK_BLOCKED", "Peak-RSS liegt über 1,5 GiB.")
    STATE["pipeline_status"] = "BENCHMARK_PASS"
    save_state()


def load_role(role: str) -> list[dict]:
    rows = []
    for day in CONFIG[f"{role}_days"]:
        features = read_table(feature_path(day))
        labels = {int(row["t"]): row for row in read_table(label_path(day))}
        for feature in features:
            t = int(feature["t"])
            if not primary_grid(t):
                continue
            row = dict(feature)
            row.update(labels[t])
            row["t"] = t
            row["date"] = day
            row["role"] = role
            rows.append(row)
    return rows


def finite(row: dict, columns: list[str]) -> bool:
    for name in columns:
        value = row.get(name)
        if value is None or not np.isfinite(value):
            return False
    return True


def common_rows(rows: list[dict]) -> list[dict]:
    columns = model_features(CONFIG, "M4")
    kept = []
    for row in rows:
        movement = row.get("movement_025")
        if movement not in (0, 1, 0.0, 1.0):
            continue
        if finite(row, columns):
            kept.append(row)
    return kept


def pack_model(rows: list[dict], name: str, log1p: list[str]) -> dict:
    prepared = prepare(rows, model_features(CONFIG, name), log1p)
    if len(prepared["y"]) != len(rows):
        raise RuntimeError(f"{name} lost rows after the common filter")
    fitted = fit_logistic(prepared["x"], prepared["y"], CONFIG)
    return {
        "columns": prepared["columns"],
        "kept": prepared["kept"],
        "dropped": prepared["dropped"],
        "mean": prepared["mean"],
        "std": prepared["std"],
        "intercept": fitted["intercept"],
        "coef": fitted["coef"],
    }


def direction_model(rows: list[dict], log1p: list[str]) -> dict:
    columns = ["signed_return_lag_10m_to_5m", "sell_notional_lag_15m_to_10m", "signed_return_5m"]
    usable = []
    for row in rows:
        if row.get("direction_025") not in ("UP_FIRST", "DOWN_FIRST"):
            continue
        if not finite(row, columns):
            continue
        usable.append(row)
    up = sum(row["direction_025"] == "UP_FIRST" for row in usable)
    down = len(usable) - up
    if len(usable) < CONFIG["decisions"]["direction_minimum_reached_cases"] or min(up, down) < CONFIG["decisions"]["direction_minimum_per_class"]:
        return {"status": "SECONDARY_DIRECTION_NOT_FIT", "n": len(usable), "up": up, "down": down, "columns": columns}
    prepared_rows = []
    for row in usable:
        item = dict(row)
        item["direction_up"] = 1.0 if row["direction_025"] == "UP_FIRST" else 0.0
        prepared_rows.append(item)
    prepared = prepare(prepared_rows, columns, log1p, "direction_up")
    fitted = fit_logistic(prepared["x"], prepared["y"], CONFIG)
    return {
        "status": "FIT",
        "columns": prepared["columns"],
        "kept": prepared["kept"],
        "dropped": prepared["dropped"],
        "mean": prepared["mean"],
        "std": prepared["std"],
        "intercept": fitted["intercept"],
        "coef": fitted["coef"],
        "n": len(usable),
        "up": up,
        "down": down,
    }


def freeze(calibration_rows: list[dict]) -> dict:
    if FROZEN_PATH.exists():
        digest = sha256_file(FROZEN_PATH)
        recorded = STATE.get("frozen_config_sha256")
        if recorded and recorded != digest:
            halt("BLOCKED", "DLR_P4_CAUSALITY_GATE_FAILED", "Die eingefrorene Konfiguration wurde verändert.")
        STATE["frozen_config_sha256"] = digest
        STATE["pipeline_status"] = "CONFIG_FROZEN"
        save_state()
        frozen_existing = read_json(FROZEN_PATH)
        if not (RESULT_DIR / "model_coefficients.json").is_file():
            atomic_write_json(RESULT_DIR / "model_coefficients.json", frozen_existing["models"])
        return frozen_existing
    log1p = list(CONFIG["features"]["log1p"])
    rows = common_rows(calibration_rows)
    if len(rows) < 30:
        halt("BLOCKED", "DLR_P4_INCOMPLETE", "Zu wenige gültige Kalibrierungsfenster.")
    models = {}
    y = np.asarray([float(row["movement_025"]) for row in rows])
    models["M0"] = {"probability": float(y.mean()), "columns": []}
    for name in ("M1", "M2", "M3", "M4"):
        models[name] = pack_model(rows, name, log1p)
    limits = {}
    m0_score = np.full(len(rows), 100.0 * models["M0"]["probability"])
    limits["M0"] = thresholds(m0_score)
    for name in ("M1", "M2", "M3", "M4"):
        applied = apply_frozen(rows, models[name], log1p)
        limits[name] = thresholds(100.0 * predict(applied["x"], models[name]))
    frozen = {
        "created_at_utc": utc_now(),
        "config_sha256": STATE["config_sha256"],
        "calibration_days": CONFIG["calibration_days"],
        "validation_days": CONFIG["validation_days"],
        "feature_order": {name: model_features(CONFIG, name) for name in ("M1", "M2", "M3", "M4")},
        "log1p": log1p,
        "not_available": CONFIG["features"]["not_available"],
        "models": models,
        "activity_thresholds": limits,
        "direction_model": direction_model(rows, log1p),
        "clock": CONFIG["clock"],
        "outcome": CONFIG["outcome"],
        "model_parameters": CONFIG["model"],
        "uncertainty": CONFIG["uncertainty"],
        "decisions": CONFIG["decisions"],
        "quality_bar": CONFIG["quality_bar"],
        "canonical_modules": canonical_inventory(),
        "calibration_row_count": len(rows),
    }
    text = __import__("json").dumps(frozen, indent=2, sort_keys=True) + "\n"
    atomic_write_text(FROZEN_PATH, text)
    os.chmod(FROZEN_PATH, 0o444)
    digest = sha256_file(FROZEN_PATH)
    audit_doc = {
        "frozen_config_sha256": digest,
        "frozen_bytes_sha256": sha256_bytes(text.encode("utf-8")),
        "created_at_utc": frozen["created_at_utc"],
        "model_coefficient_sha256": sha256_bytes(
            __import__("json").dumps(models, sort_keys=True).encode("utf-8")
        ),
    }
    atomic_write_json(FREEZE_AUDIT, audit_doc)
    atomic_write_json(RESULT_DIR / "model_coefficients.json", models)
    STATE["frozen_config_sha256"] = digest
    STATE["pipeline_status"] = "CONFIG_FROZEN"
    STATE["current_phase"] = "FREEZE_GATE"
    save_state()
    if sha256_file(FROZEN_PATH) != digest:
        halt("BLOCKED", "DLR_P4_CAUSALITY_GATE_FAILED", "Freeze-Hash stimmt nach dem Schreiben nicht.")
    return frozen


def score_rows(rows: list[dict], frozen: dict) -> dict[str, np.ndarray]:
    log1p = frozen["log1p"]
    y_ref = None
    out = {}
    out["M0"] = np.full(len(rows), frozen["models"]["M0"]["probability"])
    for name in ("M1", "M2", "M3", "M4"):
        applied = apply_frozen(rows, frozen["models"][name], log1p)
        if len(applied["y"]) != len(rows):
            raise RuntimeError(f"{name} validation rows are not the common sample")
        if y_ref is None:
            y_ref = applied["y"]
        out[name] = predict(applied["x"], frozen["models"][name])
    out["y"] = y_ref
    return out


def quantile_value(values: list[float], q: float):
    if not values:
        return None
    return float(np.quantile(np.asarray(values, dtype=float), q))


def group_table(rows: list[dict], probabilities: dict[str, np.ndarray], frozen: dict) -> list[dict]:
    table = []
    y = probabilities["y"]
    for name in ("M0", "M1", "M2", "M3", "M4"):
        bounds = frozen["activity_thresholds"].get(name)
        if bounds is None:
            low, high = -1.0, -1.0
        else:
            low, high = bounds["p33"], bounds["p67"]
        groups = [activity_group(100.0 * float(p), low, high) for p in probabilities[name]]
        for group_name in ("LOW_ACTIVITY", "NORMAL_ACTIVITY", "HIGH_ACTIVITY"):
            index = [i for i, group in enumerate(groups) if group == group_name]
            chosen = [rows[i] for i in index]
            def rate(key: str):
                values = [row.get(key) for row in chosen if row.get(key) in (0, 1, 0.0, 1.0)]
                return None if not values else float(np.mean(values))
            def direction_rate(label: str):
                return None if not chosen else float(np.mean([row.get("direction_025") == label for row in chosen]))
            ups = [row["future_max_upward_excursion_15m"] for row in chosen if row.get("future_max_upward_excursion_15m") is not None]
            downs = [row["future_max_downward_excursion_15m"] for row in chosen if row.get("future_max_downward_excursion_15m") is not None]
            absolute = [row["future_max_absolute_excursion_15m"] for row in chosen if row.get("future_max_absolute_excursion_15m") is not None]
            ranges = [row["future_price_range_15m"] for row in chosen if row.get("future_price_range_15m") is not None]
            t025 = [row["time_to_first_025"] for row in chosen if row.get("movement_025") == 1 and row.get("time_to_first_025") is not None]
            t050 = [row["time_to_first_050"] for row in chosen if row.get("movement_050") == 1 and row.get("time_to_first_050") is not None]
            table.append({
                "model": name,
                "activity_group": group_name,
                "sample_count": len(chosen),
                "movement_010": rate("movement_010"),
                "movement_020": rate("movement_020"),
                "movement_025": rate("movement_025"),
                "movement_050": rate("movement_050"),
                "movement_075": rate("movement_075"),
                "movement_100": rate("movement_100"),
                "probability_025": rate("movement_025"),
                "probability_050": rate("movement_050"),
                "probability_075": rate("movement_075"),
                "probability_100": rate("movement_100"),
                "median_max_absolute_excursion": quantile_value(absolute, 0.5),
                "p75_max_absolute_excursion": quantile_value(absolute, 0.75),
                "p90_max_absolute_excursion": quantile_value(absolute, 0.9),
                "median_future_price_range": quantile_value(ranges, 0.5),
                "median_max_up": quantile_value(ups, 0.5),
                "median_max_down": quantile_value(downs, 0.5),
                "median_max_upward_excursion": quantile_value(ups, 0.5),
                "median_max_downward_excursion": quantile_value(downs, 0.5),
                "upper_first_probability": direction_rate("UP_FIRST"),
                "lower_first_probability": direction_rate("DOWN_FIRST"),
                "neither_probability": direction_rate("RANGE_NO_TARGET"),
                "ambiguous_count": sum(row.get("direction_025") == "AMBIGUOUS" for row in chosen),
                "incomplete_count": sum(row.get("direction_025") == "DATA_INCOMPLETE" for row in chosen),
                "median_time_to_025_among_reached": quantile_value(t025, 0.5),
                "median_time_to_050_among_reached": quantile_value(t050, 0.5),
                "reached_025_count": len(t025),
                "reached_050_count": len(t050),
                "not_reached_025_count": sum(row.get("movement_025") == 0 for row in chosen),
                "mean_predicted": None if not index else float(np.mean(probabilities[name][index])),
                "observed_y": None if not index else float(np.mean(y[index])),
            })
    return table


def decide(summary: dict) -> None:
    incremental = summary["incremental"]
    metrics = {row["model"]: row for row in summary["validation_metrics"]}
    if incremental.get("brier_includes_zero") is True:
        summary["orderbook_status"] = "ORDERBOOK_INCREMENTAL_VALUE_UNCERTAIN"
    elif (
        incremental.get("relative_brier") is not None
        and incremental["relative_brier"] >= 0.02
        and incremental.get("brier_includes_zero") is False
        and incremental.get("brier_low", -1) > 0
        and summary.get("positive_days", 0) >= 2
        and summary.get("gain_survives_best_day") is True
        and incremental.get("log_loss_contradicts") is not True
    ):
        summary["orderbook_status"] = "ORDERBOOK_INCREMENTAL_VALUE_PRELIMINARY_SUPPORT"
    elif incremental.get("brier_includes_zero") is False:
        summary["orderbook_status"] = "ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED"
    else:
        summary["orderbook_status"] = "ORDERBOOK_INCREMENTAL_VALUE_UNCERTAIN"
    forecast_model = None
    for name in ("M1", "M2", "M3", "M4"):
        interval = summary["versus_m0"].get(name)
        better = interval and interval["brier"]["includes_zero"] is False and interval["brier"]["low"] > 0
        high = summary["high_low"].get(name)
        separated = high and high["high"] is not None and high["low"] is not None and high["high"] > high["low"]
        spread = summary["days_better_than_m0"].get(name, 0) >= 2
        block = metrics.get(name, {})
        calibrated = (
            block.get("mean_predicted_probability") is not None
            and abs(block["mean_predicted_probability"] - block["observed_event_probability"]) <= 0.15
        )
        if better and separated and spread and calibrated:
            forecast_model = name
            break
    if summary.get("validation_metrics") and forecast_model:
        summary["forecast_status"] = "MARKET_ACTIVITY_FORECAST_PRELIMINARY_SUPPORT"
        summary["forecast_model"] = forecast_model
    elif not summary.get("validation_metrics"):
        summary["forecast_status"] = "MARKET_ACTIVITY_FORECAST_INSUFFICIENT_DATA"
    else:
        summary["forecast_status"] = "MARKET_ACTIVITY_FORECAST_NO_OBSERVED_SUPPORT"
        summary["forecast_model"] = None
    _ = metrics


def evaluate(frozen: dict) -> None:
    STATE["current_phase"] = "P4E_FINAL_EVALUATION"
    STATE["pipeline_status"] = "FINAL_EVALUATION_RUNNING"
    save_state()
    if sha256_file(FROZEN_PATH) != STATE["frozen_config_sha256"]:
        halt("BLOCKED", "DLR_P4_CAUSALITY_GATE_FAILED", "Freeze-Hash weicht vor der Auswertung ab.")
    calibration = common_rows(load_role("calibration"))
    validation_all = load_role("validation")
    validation = common_rows(validation_all)
    if not validation:
        halt("BLOCKED", "DLR_P4_INCOMPLETE", "Keine gültigen Validierungsfenster.")
    def split(rows: list[dict]) -> tuple[list[dict], list[dict]]:
        label_key = lambda key: key.startswith(("movement", "future", "direction", "time_to")) or key in {"reference_price", "data_quality_status"}
        keys = list(rows[0])
        features = [{key: row.get(key) for key in keys if not label_key(key)} for row in rows]
        labels = [{key: row.get(key) for key in keys if label_key(key) or key in {"t", "date"}} for row in rows]
        return features, labels
    cal_x, cal_y = split(calibration)
    val_x, val_y = split(validation)
    write_table(RESULT_DIR / "calibration_features.parquet", cal_x)
    write_table(RESULT_DIR / "calibration_labels.parquet", cal_y)
    write_table(RESULT_DIR / "validation_features.parquet", val_x)
    write_table(RESULT_DIR / "validation_labels.parquet", val_y)
    cal_prob = score_rows(calibration, frozen)
    val_prob = score_rows(validation, frozen)
    y = val_prob["y"]
    days = np.asarray([row["date"] for row in validation])
    metrics = []
    curves = {}
    calibration_metrics = []
    for name in ("M0", "M1", "M2", "M3", "M4"):
        block = metric_block(y, val_prob[name])
        block["model"] = name
        block["invalid_sample_count"] = len(validation_all) - len(validation)
        metrics.append(block)
        curves[name] = calibration_curve(y, val_prob[name])
        in_sample = metric_block(cal_prob["y"], cal_prob[name])
        in_sample["model"] = name
        in_sample["sample"] = "calibration_in_sample"
        calibration_metrics.append(in_sample)
    write_csv(RESULT_DIR / "validation_metrics.csv", metrics)
    write_csv(RESULT_DIR / "calibration_metrics.csv", calibration_metrics)
    curve_rows = []
    for name, points in curves.items():
        for point in points:
            curve_rows.append({"model": name, **point})
    write_csv(RESULT_DIR / "probability_calibration.csv", curve_rows)
    daily = []
    for day in CONFIG["validation_days"]:
        mask = days == day
        if not mask.any():
            continue
        row = {"date": day}
        for name in ("M0", "M1", "M2", "M3", "M4"):
            row[f"brier_{name}"] = metric_block(y[mask], val_prob[name][mask])["brier_score"]
        row["brier_m3_minus_m4"] = None if row["brier_M3"] is None or row["brier_M4"] is None else row["brier_M3"] - row["brier_M4"]
        row["day"] = day
        daily.append(row)
    write_csv(RESULT_DIR / "daily_validation_metrics.csv", daily)
    seed = CONFIG["uncertainty"]["seed"]
    iterations = CONFIG["uncertainty"]["iterations"]
    versus = {}
    paired_rows = []
    for base, new in (("M0", "M1"), ("M1", "M2"), ("M2", "M3"), ("M3", "M4")):
        compared = paired_bootstrap(y, val_prob[base], val_prob[new], days, iterations, seed)
        versus[new if base == "M0" else new] = compared
        paired_rows.append({
            "base": base,
            "new": new,
            "brier_difference": compared["brier"]["mean"],
            "brier_low": compared["brier"]["low"],
            "brier_high": compared["brier"]["high"],
            "brier_includes_zero": compared["brier"]["includes_zero"],
            "log_loss_difference": compared["log_loss"]["mean"],
            "log_loss_low": compared["log_loss"]["low"],
            "log_loss_high": compared["log_loss"]["high"],
            "log_loss_includes_zero": compared["log_loss"]["includes_zero"],
        })
    versus_m0 = {name: paired_bootstrap(y, val_prob["M0"], val_prob[name], days, iterations, seed) for name in ("M1", "M2", "M3", "M4")}
    write_csv(RESULT_DIR / "paired_model_comparison.csv", paired_rows)
    m3 = next(row for row in metrics if row["model"] == "M3")
    m4 = next(row for row in metrics if row["model"] == "M4")
    absolute = None if m3["brier_score"] is None else m3["brier_score"] - m4["brier_score"]
    relative = None if not absolute or not m3["brier_score"] else absolute / m3["brier_score"]
    m4_vs_m3 = next(row for row in paired_rows if row["base"] == "M3" and row["new"] == "M4")
    log_contradicts = m4_vs_m3["log_loss_includes_zero"] is False and m4_vs_m3["log_loss_low"] < 0 and m4_vs_m3["log_loss_high"] < 0
    incremental = {
        "absolute_brier": absolute,
        "relative_brier": relative,
        "brier_low": m4_vs_m3["brier_low"],
        "brier_high": m4_vs_m3["brier_high"],
        "brier_includes_zero": m4_vs_m3["brier_includes_zero"],
        "log_loss_difference": m4_vs_m3["log_loss_difference"],
        "log_loss_contradicts": log_contradicts,
        "roc_auc_m3": m3.get("roc_auc"),
        "roc_auc_m4": m4.get("roc_auc"),
        "pr_auc_m3": m3.get("precision_recall_auc"),
        "pr_auc_m4": m4.get("precision_recall_auc"),
        "pr_auc_definition": "sklearn.metrics.average_precision_score",
    }
    atomic_write_json(RESULT_DIR / "incremental_orderbook_value.json", incremental)
    positive_days = sum(row["brier_m3_minus_m4"] is not None and row["brier_m3_minus_m4"] > 0 for row in daily)
    best = max(daily, key=lambda row: row["brier_m3_minus_m4"] or -1e9, default=None)
    others = [row["brier_m3_minus_m4"] for row in daily if best and row is not best and row["brier_m3_minus_m4"] is not None]
    gain_survives = bool(others) and float(np.sum(others)) > 0
    groups = group_table(validation, val_prob, frozen)
    write_csv(RESULT_DIR / "activity_group_statistics.csv", groups)
    write_csv(RESULT_DIR / "movement_probability_by_group.csv", groups)
    write_csv(RESULT_DIR / "excursion_statistics.csv", groups)
    sensitivity = []
    for name in ("M3", "M4"):
        for row in leave_one_day(y, val_prob[name], days):
            row["model"] = name
            sensitivity.append(row)
    write_csv(RESULT_DIR / "leave_one_day_out_sensitivity.csv", sensitivity)
    uncertainty = {"versus_neighbors": paired_rows, "versus_m0": versus_m0, "iterations": iterations, "seed": seed}
    atomic_write_json(RESULT_DIR / "statistical_uncertainty.json", uncertainty)
    bounds = frozen["activity_thresholds"]["M4"]
    false_high = 0
    missed = 0
    export_rows = []
    for i, row in enumerate(validation):
        decision = datetime.strptime(row["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(seconds=row["t"] + 5)
        record = {
            "date": row["date"],
            "decision_time_utc": decision.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "reference_price": row.get("reference_price"),
            "actual_movement_025": row.get("movement_025"),
            "actual_movement_050": row.get("movement_050"),
            "actual_movement_075": row.get("movement_075"),
            "actual_movement_100": row.get("movement_100"),
            "prediction_m0": float(val_prob["M0"][i]),
            "prediction_m1": float(val_prob["M1"][i]),
            "prediction_m2": float(val_prob["M2"][i]),
            "prediction_m3": float(val_prob["M3"][i]),
            "prediction_m4": float(val_prob["M4"][i]),
            "activity_group_m3": activity_group(100.0 * float(val_prob["M3"][i]), frozen["activity_thresholds"]["M3"]["p33"], frozen["activity_thresholds"]["M3"]["p67"]),
            "activity_group_m4": activity_group(100.0 * float(val_prob["M4"][i]), bounds["p33"], bounds["p67"]),
            "future_max_upward_excursion": row.get("future_max_upward_excursion_15m"),
            "future_max_downward_excursion": row.get("future_max_downward_excursion_15m"),
            "future_max_absolute_excursion": row.get("future_max_absolute_excursion_15m"),
            "data_quality_status": row.get("data_quality_status"),
        }
        export_rows.append(record)
        if record["activity_group_m4"] == "HIGH_ACTIVITY" and row.get("movement_025") == 0:
            false_high += 1
        if record["activity_group_m4"] == "LOW_ACTIVITY" and row.get("movement_025") == 1:
            missed += 1
    write_csv(RESULT_DIR / "validation_predictions_primary_grid.csv", export_rows)
    direction_note = frozen["direction_model"]["status"]
    if frozen["direction_model"]["status"] == "FIT":
        direction_rows = []
        for row in validation:
            if row.get("direction_025") not in ("UP_FIRST", "DOWN_FIRST"):
                continue
            if not finite(row, frozen["direction_model"]["columns"]):
                continue
            item = dict(row)
            item["direction_up"] = 1.0 if row["direction_025"] == "UP_FIRST" else 0.0
            direction_rows.append(item)
        if direction_rows:
            applied = apply_frozen(direction_rows, frozen["direction_model"], frozen["log1p"], "direction_up")
            probability = predict(applied["x"], frozen["direction_model"])
            block = metric_block(applied["y"], probability)
            neither = float(np.mean([row.get("direction_025") == "RANGE_NO_TARGET" for row in validation]))
            block["neither_share_of_all_validation_rows"] = neither
            block["note"] = "Direction metrics are conditional on a reached side. They are not an unconditional hit rate."
            write_csv(RESULT_DIR / "secondary_directional_results.csv", [block])
            direction_note = f"FIT. Brier {_fmt(block.get('brier_score'))}. NEITHER-Anteil aller Validierungszeilen {_fmt(neither)}. Bedingte Richtung ist keine unbedingte Trefferquote."
        else:
            direction_note = "SECONDARY_DIRECTION_NOT_FIT on validation rows"
    high_low = {}
    for name in ("M1", "M2", "M3", "M4"):
        high = next(row for row in groups if row["model"] == name and row["activity_group"] == "HIGH_ACTIVITY")
        low = next(row for row in groups if row["model"] == name and row["activity_group"] == "LOW_ACTIVITY")
        high_low[name] = {"high": high["movement_025"], "low": low["movement_025"]}
    days_better = {}
    for name in ("M1", "M2", "M3", "M4"):
        days_better[name] = sum(row[f"brier_{name}"] is not None and row["brier_M0"] is not None and row[f"brier_{name}"] < row["brier_M0"] for row in daily)
    m4_high = next(row for row in groups if row["model"] == "M4" and row["activity_group"] == "HIGH_ACTIVITY")
    m4_low = next(row for row in groups if row["model"] == "M4" and row["activity_group"] == "LOW_ACTIVITY")
    base = next(row for row in metrics if row["model"] == "M0")
    summary = {
        "technical_status": "DLR_P4_VALIDATION_COMPLETE_WITH_LIMITATIONS",
        "validation_metrics": metrics,
        "incremental": incremental,
        "versus_m0": versus_m0,
        "high_low": high_low,
        "days_better_than_m0": days_better,
        "positive_days": positive_days,
        "gain_survives_best_day": gain_survives,
        "validation_days_scored": len(daily),
        "days_available": 30,
        "days_requested": 30,
        "download_bytes": STATE.get("download_bytes_total"),
        "elapsed_seconds": STATE.get("elapsed_seconds"),
        "validation_base_rate": base.get("observed_event_probability"),
        "m0_interval_includes_zero": versus_m0["M3"]["brier"]["includes_zero"],
        "bootstrap_iterations": iterations,
        "high_minus_low_025": None if m4_high["movement_025"] is None or m4_low["movement_025"] is None else m4_high["movement_025"] - m4_low["movement_025"],
        "high_025": m4_high["movement_025"],
        "high_050": m4_high["movement_050"],
        "high_075": m4_high["movement_075"],
        "high_100": m4_high["movement_100"],
        "high_n": m4_high["sample_count"],
        "low_025": m4_low["movement_025"],
        "low_050": m4_low["movement_050"],
        "low_075": m4_low["movement_075"],
        "low_100": m4_low["movement_100"],
        "low_n": m4_low["sample_count"],
        "high_upper": m4_high["upper_first_probability"],
        "high_lower": m4_high["lower_first_probability"],
        "false_high_count": false_high,
        "missed_move_count": missed,
        "direction_note": direction_note,
        "quality_note": quality_note(),
    }
    decide(summary)
    if summary["forecast_status"] == "MARKET_ACTIVITY_FORECAST_PRELIMINARY_SUPPORT" and summary["orderbook_status"] == "ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED":
        summary["simpler_source_note"] = "Die einfacheren Quellen tragen die Bewegungsschätzung. Das Orderbook hat keinen belegten Zusatz geliefert."
        summary["next_step"] = "Die Orderbook-Zusatzsuche wird eingestellt. Eine spätere Prüfung darf nur die einfacheren Quellen verwenden und braucht einen neuen Auftrag."
    elif summary["orderbook_status"] != "ORDERBOOK_INCREMENTAL_VALUE_PRELIMINARY_SUPPORT":
        summary["simpler_source_note"] = "Ein Orderbook-Zusatz wird nicht weiter optimiert. Einfachere Quellen bleiben der Vergleichsmaßstab."
        summary["next_step"] = "Keine neue Orderbook-Optimierung. Keine Strategie und keine Poolintegration aus diesem Ergebnis."
    else:
        summary["simpler_source_note"] = "Das Orderbook hat die vorab gesetzte 2-Prozent-Grenze in dieser Stichprobe erreicht. Das ist kein Handelsnachweis."
        summary["next_step"] = "Keine Umsetzung in PD1. Eine spätere prospektive Prüfung wäre ein eigener Auftrag."
    atomic_write_json(RESULT_DIR / "dlr_p4_summary.json", summary)
    chart_resources(load_resource_rows(), CHART_DIR / "01_archive_resources.png")
    chart_base_rates(validation_all + load_role("calibration"), CHART_DIR / "02_base_rates.png")
    chart_models(metrics, CHART_DIR / "03_model_comparison.png")
    chart_calibration({"M3": curves["M3"], "M4": curves["M4"]}, CHART_DIR / "04_calibration.png")
    chart_groups(groups, CHART_DIR / "05_activity_groups.png")
    chart_incremental(daily, {"low": incremental["brier_low"], "high": incremental["brier_high"]}, CHART_DIR / "06_incremental_orderbook.png")
    chart_excursions(groups, CHART_DIR / "07_excursions.png")
    chart_examples(export_rows, CHART_DIR / "08_examples.png")
    write_reports(summary, calibration_metrics)
    export_zip()
    with LOCK:
        refresh_runtime()
        STATE["pipeline_status"] = "COMPLETE"
        STATE["current_phase"] = "COMPLETE"
        STATE["final_report_path"] = str(REPORT_DIR / "DLR_P4_FINAL_REPORT.md")
        STATE["export_zip_path"] = str(ROOT / "audits" / "DLR_P4_RESEARCH_EXPORT.zip")
    save_state()
    update_research_status(
        ROOT,
        "\n".join([
            f"**DLR-P4:** `{summary['technical_status']}`",
            "",
            f"Bewegungsprognose: `{summary['forecast_status']}`",
            "",
            f"Orderbook: `{summary['orderbook_status']}`",
            "",
            "Retrospektiver Holdout. Keine Strategie, keine Pools, keine Live-Orders.",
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
        ]),
    )


def _fmt(value) -> str:
    return "n/a" if value is None else f"{float(value):.4f}"


def quality_note() -> str:
    parts = []
    for path in sorted(DAY_DIR.glob("*.json")):
        row = read_json(path)
        if row.get("status") != "DAY_COMPLETE":
            parts.append(f"{row.get('date')} {row.get('status')}")
            continue
        parts.append(
            f"{row['date']}: gültig {row.get('valid_seconds')}, fehlend {row.get('missing_seconds')}, "
            f"u_jump {row.get('u_jump')}, Trade-Lücken {row.get('trade_gaps')}"
        )
    return "Qualitätsgrenze eingehalten. " + " | ".join(parts)


def load_resource_rows() -> list[dict]:
    rows = []
    for path in sorted(DAY_DIR.glob("*.json")):
        row = read_json(path)
        if row.get("status") == "DAY_COMPLETE":
            rows.append(row)
    return rows


def write_reports(summary: dict, calibration_metrics: list[dict]) -> None:
    cal = ["# DLR-P4C Kalibrierung", "", "Die Kennzahlen hier sind In-Sample auf den zehn Kalibrierungstagen. Sie sind keine Validierung.", ""]
    for row in calibration_metrics:
        cal.append(f"- {row['model']}: Brier {_fmt(row.get('brier_score'))}, n={row.get('valid_sample_count')}")
    cal.append("")
    cal.append("Die Koeffizienten stehen in der eingefrorenen Datei und werden danach nicht neu geschätzt.")
    atomic_write_text(REPORT_DIR / "DLR_P4C_CALIBRATION_REPORT.md", "\n".join(cal) + "\n")
    val = ["# DLR-P4D Validierung", "", "Primäre Kennzahl ist der Brier Score auf dem nicht überlappenden 15-Minuten-Raster. Niedriger ist besser.", ""]
    for row in summary["validation_metrics"]:
        val.append(
            f"- {row['model']}: Brier {_fmt(row.get('brier_score'))}, LogLoss {_fmt(row.get('log_loss'))}, "
            f"ROC {_fmt(row.get('roc_auc'))}, PR-AUC {_fmt(row.get('precision_recall_auc'))}, n={row.get('valid_sample_count')}"
        )
    val.append("")
    val.append(f"Orderbook-Status: `{summary['orderbook_status']}`")
    val.append(f"Prognose-Status: `{summary['forecast_status']}`")
    atomic_write_text(REPORT_DIR / "DLR_P4D_VALIDATION_REPORT.md", "\n".join(val) + "\n")
    write_final(REPORT_DIR / "DLR_P4_FINAL_REPORT.md", summary)


def export_zip() -> None:
    target = ROOT / "audits" / "DLR_P4_RESEARCH_EXPORT.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    include = []
    for folder, pattern in (
        (REPORT_DIR, "DLR_P4*.md"),
        (RESULT_DIR, "*.csv"),
        (RESULT_DIR, "*.json"),
        (CHART_DIR, "*.png"),
        (ROOT / "src" / "dlr_p4", "*.py"),
        (ROOT / "tests" / "dlr_p4", "*.py"),
        (ROOT / "configs", "dlr_p4*.json"),
        (DAY_DIR, "*.json"),
    ):
        include.extend(folder.glob(pattern))
    include.append(STATE_PATH)
    temporary = target.with_suffix(".zip.part")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as handle:
        for path in include:
            if not path.is_file():
                continue
            if path.stat().st_size > 8 * 1024 * 1024:
                continue
            handle.write(path, path.relative_to(ROOT).as_posix())
    if temporary.stat().st_size > 30 * 1024 * 1024:
        temporary.unlink()
        halt("FAILED", "DLR_P4_INCOMPLETE", "Export überschreitet 30 MiB.")
    os.replace(temporary, target)
    with zipfile.ZipFile(target) as handle:
        bad = handle.testzip()
    if bad:
        halt("FAILED", "DLR_P4_INCOMPLETE", f"ZIP-Prüfung fehlgeschlagen: {bad}")


def canonical_inventory() -> dict:
    return {
        "orderbook_replay": "src/dlr_p3a/pass_day.py stream, which calls src/dlr_p2/replay.py _apply and ResearchBook",
        "book_decomposition": "src/dlr_p2b decomposition via pass_day.prepare_side, limits, band_notional, decompose_side",
        "trades": "src/dlr_p3/series.py load_trade_tape",
        "cvd": "research_charts/orderflow_indicators.py apply_cvd, called by src/dlr_p3a/analyze.py cvd_line",
        "opi": "research_charts/orderflow_price_impact_v1.py compute_opi_metrics, called only for the 15-minute window",
        "first_passage": "src/dlr_p3a/analyze.py scan_distances and _carry",
        "not_copied": "No OPI, CVD or book reconstruction was reimplemented.",
    }


def acquire_lock():
    """Reuse the shell lock when it was inherited. A second open file description would conflict."""
    inherited = os.environ.get("DLR_P4_LOCK_FD")
    if inherited:
        return os.fdopen(int(inherited), "a+")
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = LOCK_PATH.open("a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("DLR-P4 lock is already held", flush=True)
        raise SystemExit(1)
    return handle


def init_state() -> None:
    global STATE, CONFIG, DOWNLOADS
    CONFIG = read_json(CONFIG_PATH)
    existing = read_json(STATE_PATH) if STATE_PATH.is_file() else None
    if existing and existing.get("pipeline_status") == "COMPLETE":
        print("DLR-P4 is already complete", flush=True)
        raise SystemExit(0)
    STATE = existing or {}
    STATE.setdefault("pipeline_id", "dlr-p4-20261129")
    STATE.setdefault("started_at_utc", utc_now())
    STATE["config_sha256"] = sha256_file(CONFIG_PATH)
    STATE["pipeline_status"] = "INITIALIZING"
    STATE["current_phase"] = "INITIALIZING"
    STATE["current_date"] = None
    STATE["current_step"] = "START"
    STATE["last_heartbeat_utc"] = utc_now()
    STATE["calibration_days_total"] = 10
    STATE["validation_days_total"] = 20
    STATE.setdefault("calibration_days_completed", 0)
    STATE.setdefault("validation_days_completed", 0)
    finished_days = [path for path in DAY_DIR.glob("*.json") if read_json(path).get("status") == "DAY_COMPLETE"]
    if finished_days:
        STATE["error_count"] = int(STATE.get("error_count") or 0)
    else:
        STATE["error_count"] = 0
        STATE["last_error"] = None
    STATE["download_bytes_total"] = int(STATE.get("download_bytes_total") or 0)
    DOWNLOADS["bytes"] = STATE["download_bytes_total"]
    STATE["current_rss_bytes"] = rss_bytes()
    STATE["peak_rss_bytes"] = int(STATE.get("peak_rss_bytes") or 0)
    save_state()


def validation_already_opened() -> bool:
    for day in CONFIG["validation_days"]:
        if book_path(day).is_file() or trade_path(day).is_file() or day_state_path(day).is_file():
            return True
    return False


def main() -> None:
    lock_handle = acquire_lock()
    signal.signal(signal.SIGTERM, on_term)
    PID_PATH.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    for folder in (DAY_DIR, RESULT_DIR, CHART_DIR, REPORT_DIR, RAW_BOOK, RAW_TRADE, ROOT / "logs" / "dlr_p4", ROOT / "audits"):
        folder.mkdir(parents=True, exist_ok=True)
    init_state()
    thread = threading.Thread(target=heartbeat, name="dlr-p4-heartbeat", daemon=True)
    thread.start()
    try:
        preflight()
        atomic_write_json(RESULT_DIR / "canonical_module_inventory.json", canonical_inventory())
        atomic_write_json(RESULT_DIR / "causality_audit.json", {
            "observation": "[T-W, T)",
            "decision": "T+5 seconds",
            "future": "[T+5, T+905)",
            "primary_grid": "t >= 900 and (t-900) % 900 == 0",
            "cross_midnight": "DATA_INCOMPLETE, next day is not joined",
            "normalization": "means and standard deviations are fit on calibration rows only",
            "features_do_not_read_the_delay_or_the_future": True,
        })
        inventory = audit()
        STATE["current_phase"] = "P4B_SINGLE_DAY_BENCHMARK"
        STATE["pipeline_status"] = "BENCHMARK_RUNNING"
        save_state()
        benchmark = process_day(CONFIG["benchmark_day"], "calibration")
        benchmark_gate(benchmark, inventory)
        STATE["current_phase"] = "P4C_CALIBRATION"
        STATE["pipeline_status"] = "CALIBRATION_RUNNING"
        save_state()
        for day in CONFIG["calibration_days"]:
            process_day(day, "calibration")
            STATE["calibration_days_completed"] = count_complete("calibration")
            save_state()
        STATE["pipeline_status"] = "CALIBRATION_COMPLETE"
        save_state()
        if validation_already_opened() and not FROZEN_PATH.exists():
            halt("BLOCKED", "DLR_P4_CAUSALITY_GATE_FAILED", "Validierungsdateien existieren ohne Freeze.")
        frozen = freeze(load_role("calibration"))
        STATE["current_phase"] = "P4D_HISTORICAL_VALIDATION"
        STATE["pipeline_status"] = "VALIDATION_RUNNING"
        save_state()
        for day in CONFIG["validation_days"]:
            if sha256_file(FROZEN_PATH) != STATE["frozen_config_sha256"]:
                halt("BLOCKED", "DLR_P4_CAUSALITY_GATE_FAILED", "Freeze-Hash geändert während der Validierung.")
            process_day(day, "validation")
            STATE["validation_days_completed"] = count_complete("validation")
            save_state()
        STATE["pipeline_status"] = "VALIDATION_COMPLETE"
        save_state()
        evaluate(frozen)
        log_beat()
    except SystemExit:
        raise
    except Exception as exc:
        STATE["last_error"] = f"{type(exc).__name__}: {exc}"
        STATE["pipeline_status"] = "PAUSED_RESOURCE_LIMIT" if "download limit" in str(exc) else "FAILED"
        STATE["technical_status"] = "DLR_P4_RESOURCE_LIMIT_REACHED" if "download limit" in str(exc) else "DLR_P4_INCOMPLETE"
        STATE["error_count"] = int(STATE.get("error_count") or 0) + 1
        save_state()
        traceback.print_exc()
        raise SystemExit(1)
    finally:
        STOP.set()
        lock_handle.close()


if __name__ == "__main__":
    main()
