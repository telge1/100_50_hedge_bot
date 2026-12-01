#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import hlm_live_active_for_symbol
from fixed_cycle_hedge_bot.order_cancel_scope_v1 import cancel_open_orders_preserving_hlm
from fixed_cycle_hedge_bot.order_manager import BybitOrderManager

BOT_ROOT = PROJECT_ROOT / "live_bots" / "short_hedge_bot"
CONFIG_PATH = PROJECT_ROOT / "live_bots" / "100_50_hedge_bot" / "config" / "config.yaml"
LOG_PATH = BOT_ROOT / "logs" / "safety_order_watchdog.log"
DEBUG_LOG_PATH = BOT_ROOT / "logs" / "safety_order_watchdog_debug.jsonl"
SIGNIFICANT_DEBUG_EVENTS = {
    "safety_action_required",
    "safety_action_result",
}
STOP_SCRIPT = BOT_ROOT / "shared_scripts" / "stop_with_cleanup.sh"
RETRY_DELAYS = [0.0, 2.0, 2.0, 3.0]


def setup_logger() -> logging.Logger:
    logger = logging.getLogger("safety_order_watchdog")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        logger.handlers.clear()
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(file_handler)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    logger.addHandler(console_handler)
    return logger


def _validate_runner_process(bot_name: str, logger: logging.Logger) -> bool:
    bot_name = bot_name.lower()
    bot_dir = BOT_ROOT / bot_name
    run_dir = bot_dir / "run"
    primary_pid_file = run_dir / "bot.pid"
    legacy_pid_file = bot_dir / "pids" / "fixed_cycle_bot.pid"

    def _read_pid_file(path: Path) -> int | None:
        if not path.exists():
            return None
        try:
            text = path.read_text(encoding="utf-8").strip()
        except Exception:
            return None
        try:
            pid_value = int(text)
        except (TypeError, ValueError):
            return None
        if pid_value <= 0:
            return None
        return pid_value

    def _pid_looks_like_runner(pid_value: int) -> bool:
        proc_cmd = Path(f"/proc/{pid_value}/cmdline")
        if not proc_cmd.exists():
            return False
        try:
            cmdline = proc_cmd.read_bytes().replace(b"\x00", b" ").decode("utf-8", "ignore")
        except Exception:
            return False
        tokens = [
            "fixed_cycle_hedge_bot.runner",
            f"--bot-name {bot_name}",
            str(PROJECT_ROOT),
        ]
        return all(token in cmdline for token in tokens)

    def _scan_runner_pids() -> list[int]:
        try:
            process = subprocess.run(
                ["ps", "-o", "pid=", "-o", "args=", "-C", "python", "-C", "python3"],
                capture_output=True,
                text=True,
                check=False,
            )
        except Exception as exc:
            logger.info(
                "watchdog_runner_scan_failed bot=%s error=%s",
                bot_name,
                exc,
            )
            return []
        pids: list[int] = []
        for line in process.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(maxsplit=1)
            if len(parts) != 2:
                continue
            pid_str, args = parts
            if (
                "fixed_cycle_hedge_bot.runner" in args
                and f"--bot-name {bot_name}" in args
                and str(PROJECT_ROOT) in args
            ):
                try:
                    pids.append(int(pid_str))
                except (TypeError, ValueError):
                    continue
        return pids

    runner_pid: int | None = None
    runner_source: str | None = None

    candidate = _read_pid_file(primary_pid_file)
    if candidate is not None and _pid_looks_like_runner(candidate):
        runner_pid = candidate
        runner_source = "run_pid_file"
    else:
        legacy_candidate = _read_pid_file(legacy_pid_file)
        if legacy_candidate is not None and _pid_looks_like_runner(legacy_candidate):
            runner_pid = legacy_candidate
            runner_source = "legacy_pid_file"
        else:
            scanned = _scan_runner_pids()
            if scanned:
                runner_pid = scanned[0]
                runner_source = "process_scan"

    if runner_pid is not None and (
        not primary_pid_file.exists() or _read_pid_file(primary_pid_file) != runner_pid
    ):
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            primary_pid_file.write_text(str(runner_pid), encoding="utf-8")
            logger.info(
                "watchdog_runner_pid_recovered bot=%s source=%s pid=%s",
                bot_name,
                runner_source,
                runner_pid,
            )
        except Exception as exc:
            logger.info(
                "watchdog_runner_pid_recover_failed bot=%s source=%s pid=%s error=%s",
                bot_name,
                runner_source,
                runner_pid,
                exc,
            )

    runtime_state = load_bot_runtime_state(bot_name, logger)
    strategy_state = runtime_state.get("strategy_state") or {}
    active_orders = runtime_state.get("active_orders") or []
    status_payload = _load_bot_status(bot_name, logger)
    state_active = _strategy_state_looks_active(strategy_state, active_orders)
    status_inactive = _status_clearly_inactive(status_payload)

    if runner_pid is not None:
        logger.info(
            "watchdog_profile_checked bot=%s runner_status=active pid=%s source=%s state_active=%s status_inactive=%s",
            bot_name,
            runner_pid,
            runner_source,
            state_active,
            status_inactive,
        )
        return True

    if state_active:
        logger.warning(
            "watchdog_runner_missing_but_state_active bot=%s state_path=%s",
            bot_name,
            runtime_state.get("path"),
        )
        logger.info(
            "watchdog_profile_checked bot=%s runner_status=missing state_active=%s status_inactive=%s",
            bot_name,
            state_active,
            status_inactive,
        )
        return True

    if not state_active and status_inactive:
        logger.info(
            "watchdog_runner_validation_failed_but_state_inactive bot=%s status=%s",
            bot_name,
            (status_payload.get("status") if isinstance(status_payload, dict) else None),
        )
        logger.info(
            "watchdog_profile_skipped_inactive bot=%s reason=status_inactive",
            bot_name,
        )
        return False

    logger.info(
        "watchdog_profile_checked bot=%s runner_status=missing state_active=%s status_inactive=%s",
        bot_name,
        state_active,
        status_inactive,
    )
    return True


def write_debug_event(logger: logging.Logger, event_name: str, payload: dict[str, Any]) -> None:
    if event_name not in SIGNIFICANT_DEBUG_EVENTS:
        return
    try:
        DEBUG_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {"timestamp": datetime.now().astimezone().isoformat(), "event": event_name, **payload}
        with DEBUG_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as exc:
        logger.warning("Failed to write debug event %s: %s", event_name, exc)


def _cleanup_flat_runtime_state(
    bot_name: str,
    logger: logging.Logger,
    runtime_state_payload: Mapping[str, Any],
) -> None:
    state_path_str = runtime_state_payload.get("path")
    if not state_path_str:
        return
    state_path = Path(state_path_str)
    if not state_path.exists():
        return
    try:
        raw = state_path.read_text(encoding="utf-8")
        payload = json.loads(raw) or {}
    except Exception as exc:
        logger.info(
            "watchdog_flat_runtime_state_cleanup_read_failed bot=%s path=%s error=%s",
            bot_name,
            state_path,
            exc,
        )
        return
    if not isinstance(payload, dict):
        return

    strategy_state = payload.get("strategy_state") or {}
    if not isinstance(strategy_state, Mapping):
        strategy_state = {}
    strategy_state = dict(strategy_state)

    # Beide active_orders-Felder leeren.
    payload["active_orders"] = []
    strategy_state["active_orders"] = []

    # Qty-/Entry-/Flat-Marker neutralisieren.
    for key in (
        "initial_entry_submitted",
        "initial_structure_built",
        "trade_active",
        "emergency_flat_required",
        "emergency_flat_in_progress",
    ):
        strategy_state[key] = False

    for key in (
        "initial_long_qty",
        "initial_short_qty",
        "long_qty",
        "short_qty",
    ):
        strategy_state[key] = 0.0

    # Cycle-State-Marker neutralisieren.
    cycle_state = strategy_state.get("cycle_state") or {}
    if not isinstance(cycle_state, Mapping):
        cycle_state = {}
    cycle_state = dict(cycle_state)
    for key in (
        "trade_active",
        "refill_required",
        "refill_in_progress",
        "short_reduce_pending",
        "long_add_pending",
        "cycle_waiting_for_short_tp",
    ):
        cycle_state[key] = False
    strategy_state["cycle_state"] = cycle_state

    payload["strategy_state"] = strategy_state

    try:
        state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info(
            "watchdog_flat_runtime_state_cleanup_applied bot=%s path=%s",
            bot_name,
            state_path,
        )
    except Exception as exc:
        logger.info(
            "watchdog_flat_runtime_state_cleanup_write_failed bot=%s path=%s error=%s",
            bot_name,
            state_path,
            exc,
        )

def _load_bot_status(bot_name: str, logger: logging.Logger) -> dict[str, Any]:
    status_path = BOT_ROOT / bot_name.lower() / "run" / "status.json"
    if not status_path.exists():
        return {}
    try:
        raw = status_path.read_text(encoding="utf-8")
    except Exception as exc:
        logger.info("watchdog_status_read_failed bot=%s path=%s error=%s", bot_name, status_path, exc)
        return {}
    try:
        data = json.loads(raw) or {}
    except Exception as exc:
        logger.info("watchdog_status_parse_failed bot=%s path=%s error=%s", bot_name, status_path, exc)
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def _status_clearly_inactive(status_payload: dict[str, Any] | None) -> bool:
    if not isinstance(status_payload, dict):
        return False
    status_value = str(status_payload.get("status") or "").strip().lower()
    return status_value in {"stopped", "idle", "inactive"}


def _strategy_state_looks_active(
    strategy_state: Mapping[str, Any] | None,
    active_orders: list[Mapping[str, Any]] | None,
) -> bool:
    state = dict(strategy_state or {})
    orders = list(active_orders or [])

    if state.get("initial_entry_submitted") or state.get("initial_structure_built"):
        return True
    if state.get("trade_active"):
        return True
    if state.get("active_orders"):
        return True
    if orders:
        return True

    for key in ("initial_long_qty", "initial_short_qty", "long_qty", "short_qty"):
        try:
            value = float(state.get(key) or 0.0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return True

    bot_state = str(state.get("bot_state") or "").strip().upper()
    if bot_state and bot_state not in {"IDLE", "STOPPED", "CLOSED"}:
        return True

    cycle_state = state.get("cycle_state") or {}
    if isinstance(cycle_state, Mapping):
        if (
            cycle_state.get("trade_active")
            or cycle_state.get("refill_in_progress")
            or cycle_state.get("refill_required")
        ):
            return True

    if state.get("emergency_flat_required") or state.get("emergency_flat_in_progress"):
        return True

    return False


def required_groups_for_position(long_qty: float, short_qty: float) -> list[str]:
    groups: list[str] = []
    if long_qty > 0:
        groups.append("long_exit")
    if short_qty > 0:
        groups.append("short_exit")
    if long_qty > 0 or short_qty > 0:
        groups.append("cycle")
    return groups


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Safety watchdog for fixed-cycle hedge bots")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--once", action="store_true", help="Run the check exactly once (default behavior)")
    group.add_argument("--loop", action="store_true", help="Continuous loop with --interval wait")
    parser.add_argument("--interval", type=int, default=60, help="Loop interval in seconds when --loop is set")
    parser.add_argument("--dry-run", action="store_true", help="Log actions but do not cancel/close/kill")
    return parser.parse_args()


def load_profile_accounts(logger: logging.Logger) -> Mapping[str, dict[str, Any]]:
    if not CONFIG_PATH.exists():
        logger.error("Config file missing: %s", CONFIG_PATH)
        return {}
    try:
        raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        logger.exception("Failed to parse %s", CONFIG_PATH)
        return {}

    accounts: dict[str, dict[str, Any]] = {}
    for name, data in raw.items():
        profile_name = str(name).lower()
        if not profile_name.startswith("short_bot_"):
            continue
        if (
            isinstance(data, dict)
            and "api_key" in data
            and "secret_key" in data
        ):
            accounts[profile_name] = data
    return accounts


def _read_json_file(path: Path, logger: logging.Logger) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to read json file %s: %s", path, exc, exc_info=False)
        return {}
    return payload if isinstance(payload, dict) else {}


def _normalized_symbol_from_payload(payload: Mapping[str, Any]) -> str | None:
    symbol = payload.get("symbol")
    if symbol is None:
        return None
    normalized = str(symbol).strip().upper()
    return normalized or None


def resolve_bot_metadata(bot_name: str, logger: logging.Logger) -> tuple[str, str] | None:
    bot_name = bot_name.lower()
    bot_root = BOT_ROOT / bot_name

    config_path = bot_root / "config" / "fixed_cycle_config.json"
    runtime_config_path = bot_root / "run" / "fixed_cycle_config.runtime.json"
    reserved_coin_path = bot_root / "run" / "reserved_best_coin.json"
    state_path = bot_root / "state" / "fixed_cycle_state.json"

    config_payload = _read_json_file(config_path, logger)
    runtime_payload = _read_json_file(runtime_config_path, logger)
    reserved_payload = _read_json_file(reserved_coin_path, logger)
    state_payload = _read_json_file(state_path, logger)

    category = (
        runtime_payload.get("category")
        or config_payload.get("category")
        or "linear"
    )

    symbol_candidates: list[tuple[str, str]] = []

    runtime_symbol = _normalized_symbol_from_payload(runtime_payload)
    if runtime_symbol:
        symbol_candidates.append(("runtime_config", runtime_symbol))

    reserved_symbol = _normalized_symbol_from_payload(reserved_payload)
    if reserved_symbol:
        symbol_candidates.append(("reserved_best_coin", reserved_symbol))

    state_symbol = _normalized_symbol_from_payload(state_payload)
    if state_symbol:
        symbol_candidates.append(("state_symbol", state_symbol))

    strategy_state = state_payload.get("strategy_state") or {}
    if isinstance(strategy_state, Mapping):
        strategy_symbol = _normalized_symbol_from_payload(strategy_state)
        if strategy_symbol:
            symbol_candidates.append(("strategy_state.symbol", strategy_symbol))
        cycle_state = strategy_state.get("cycle_state") or {}
        if isinstance(cycle_state, Mapping):
            cycle_symbol = _normalized_symbol_from_payload(cycle_state)
            if cycle_symbol:
                symbol_candidates.append(("cycle_state.symbol", cycle_symbol))

    config_symbol = _normalized_symbol_from_payload(config_payload)
    if config_symbol:
        symbol_candidates.append(("config", config_symbol))

    seen: set[str] = set()
    deduped: list[tuple[str, str]] = []
    for source, symbol in symbol_candidates:
        if symbol in seen:
            continue
        seen.add(symbol)
        deduped.append((source, symbol))

    if not deduped:
        logger.warning("No symbol found for bot %s; skipping", bot_name)
        return None

    selected_source, selected_symbol = deduped[0]
    if len(deduped) > 1:
        logger.info(
            "watchdog_resolved_symbol_candidates bot=%s selected_symbol=%s selected_source=%s candidates=%s",
            bot_name,
            selected_symbol,
            selected_source,
            deduped,
        )

    return (selected_symbol, category or "linear")


def load_bot_runtime_state(bot_name: str, logger: logging.Logger) -> dict[str, Any]:
    state_path = BOT_ROOT / bot_name.lower() / "state" / "fixed_cycle_state.json"
    if not state_path.exists():
        return {"path": str(state_path), "strategy_state": {}, "active_orders": []}
    try:
        payload = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to read strategy state for %s: %s", bot_name, exc, exc_info=False)
        return {"path": str(state_path), "strategy_state": {}, "active_orders": []}
    strategy_state = payload.get("strategy_state") if isinstance(payload, dict) else {}
    active_orders = payload.get("active_orders") if isinstance(payload, dict) else []
    return {
        "path": str(state_path),
        "strategy_state": strategy_state if isinstance(strategy_state, dict) else {},
        "active_orders": active_orders if isinstance(active_orders, list) else [],
    }


def detect_active_symbol_and_qty(
    order_manager: BybitOrderManager, symbol: str, category: str
) -> tuple[str | None, float, float]:
    settle_coin = "USDT" if str(category or "").lower() == "linear" else None
    positions = order_manager.fetch_positions(
        symbol=None,
        category=category,
        settle_coin=settle_coin,
    )
    if not positions and symbol:
        positions = order_manager.fetch_positions(symbol=symbol, category=category)
    if not positions:
        return None, 0.0, 0.0
    totals: dict[str, dict[str, float]] = {}
    for pos in positions:
        symbol = str(pos.get("symbol") or "").upper()
        if not symbol:
            info = pos.get("info") or {}
            symbol = str(info.get("symbol") or "").upper()
        if not symbol:
            continue
        size_raw = pos.get("size") or (pos.get("info") or {}).get("size")
        try:
            size = float(size_raw or 0)
        except (TypeError, ValueError):
            continue
        if size <= 0:
            continue
        side = str(pos.get("side") or (pos.get("info") or {}).get("side") or "").lower()
        entry = totals.setdefault(symbol, {"long": 0.0, "short": 0.0})
        if side in {"buy", "long"}:
            entry["long"] += size
        elif side in {"sell", "short"}:
            entry["short"] += size
    if not totals:
        return None, 0.0, 0.0
    symbol, data = max(totals.items(), key=lambda x: x[1]["long"] + x[1]["short"])
    return symbol, data["long"], data["short"]


def _normalize_symbol_candidate(value: Any) -> str | None:
    symbol = str(value or "").strip().upper()
    return symbol or None


def _extract_symbol_candidates_from_orders(orders: list[Mapping[str, Any]] | None) -> list[str]:
    symbols: list[str] = []
    for order in orders or []:
        if not isinstance(order, Mapping):
            continue
        candidates: list[Any] = [order.get("symbol")]
        metadata = order.get("metadata")
        if isinstance(metadata, Mapping):
            candidates.append(metadata.get("symbol"))
        for candidate in candidates:
            normalized = _normalize_symbol_candidate(candidate)
            if normalized:
                symbols.append(normalized)
    return symbols


def _build_symbol_candidates(
    config_symbol: str,
    strategy_state: Mapping[str, Any],
    status_payload: Mapping[str, Any],
    root_active_orders: list[Mapping[str, Any]] | None,
) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []

    top_level_symbol = _normalize_symbol_candidate(strategy_state.get("symbol"))
    if top_level_symbol:
        candidates.append(("strategy_state.symbol", top_level_symbol))

    cycle_state = strategy_state.get("cycle_state") or {}
    if isinstance(cycle_state, Mapping):
        cycle_symbol = _normalize_symbol_candidate(cycle_state.get("symbol"))
        if cycle_symbol:
            candidates.append(("cycle_state.symbol", cycle_symbol))

    status_symbol = _normalize_symbol_candidate(status_payload.get("symbol"))
    if status_symbol:
        candidates.append(("status.symbol", status_symbol))

    for order_symbol in _extract_symbol_candidates_from_orders(root_active_orders):
        candidates.append(("root_active_orders", order_symbol))

    strategy_active_orders = strategy_state.get("active_orders")
    if isinstance(strategy_active_orders, list):
        for order_symbol in _extract_symbol_candidates_from_orders(strategy_active_orders):
            candidates.append(("strategy_state.active_orders", order_symbol))

    normalized_config_symbol = _normalize_symbol_candidate(config_symbol)
    if normalized_config_symbol:
        candidates.append(("config_symbol", normalized_config_symbol))

    deduped: list[tuple[str, str]] = []
    seen: set[str] = set()
    for source, symbol in candidates:
        if symbol in seen:
            continue
        seen.add(symbol)
        deduped.append((source, symbol))
    return deduped


def _probe_symbol_candidates(
    order_manager: BybitOrderManager,
    category: str,
    candidates: list[tuple[str, str]],
) -> tuple[str | None, float, float, str | None, list[dict[str, Any]]]:
    probe_results: list[dict[str, Any]] = []
    for source, symbol in candidates:
        long_qty, short_qty = fetch_positions(order_manager, symbol, category)
        probe_results.append(
            {
                "source": source,
                "symbol": symbol,
                "long_qty": long_qty,
                "short_qty": short_qty,
            }
        )
        if long_qty > 0 or short_qty > 0:
            return symbol, long_qty, short_qty, source, probe_results
    return None, 0.0, 0.0, None, probe_results


def summarize_order(order: Mapping[str, Any]) -> dict[str, Any]:
    def safe_str(value: Any) -> str:
        return str(value) if value is not None else ""

    def safe_float(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    summary = {
        "orderLinkId": safe_str(order.get("orderLinkId") or order.get("order_link_id") or order.get("clientOrderId")),
        "client_order_id": safe_str(order.get("client_order_id")),
        "purpose": safe_str(order.get("purpose")),
        "side": safe_str(order.get("side")),
        "qty": safe_float(order.get("qty")),
        "status": safe_str(order.get("orderStatus") or order.get("order_status")),
    }
    return summary


def extract_order_signature(order: Mapping[str, Any]) -> str:
    pieces: list[str] = []
    for key in ("orderLinkId", "clientOrderId", "order_link_id", "client_order_id", "purpose"):
        value = order.get(key)
        if isinstance(value, str) and value:
            pieces.append(value.upper())
    return " ".join(pieces)



def _is_long_exit_signature(signature: str) -> bool:
    return (
        "LONG_TP_EXIT" in signature
        or "LONG_TP_EXIT_RECOVERY" in signature
        or "LONG_SL_EXIT" in signature
        or "LONG_SL_EXIT_RECOVERY" in signature
    )


def _is_short_exit_signature(signature: str) -> bool:
    return (
        "SHORT_TP_EXIT" in signature
        or "SHORT_TP_EXIT_RECOVERY" in signature
        or "SHORT_SL_EXIT" in signature
        or "SHORT_SL_EXIT_RECOVERY" in signature
    )


def classify_order_groups(
    exchange_orders: list[Mapping[str, Any]],
    persisted_orders: list[Mapping[str, Any]] | None = None,
) -> tuple[dict[str, bool], list[dict[str, Any]]]:
    groups = {"long_exit": False, "short_exit": False, "cycle": False, "refill": False}
    summary: list[dict[str, Any]] = []
    for order in exchange_orders:
        signature = extract_order_signature(order)
        summary.append(summarize_order(order))
        if _is_long_exit_signature(signature):
            groups["long_exit"] = True
        if _is_short_exit_signature(signature):
            groups["short_exit"] = True
        if "CYCLE_" in signature:
            groups["cycle"] = True
        if "REFILL_LONG" in signature or "REFILL_SHORT" in signature:
            groups["refill"] = True
    for order in persisted_orders or []:
        signature = extract_order_signature(order)
        summary.append(summarize_order(order))
        # Exit orders may be synthetic/trading-stop based and can still be represented only in runtime state.
        if _is_long_exit_signature(signature):
            groups["long_exit"] = True
        if _is_short_exit_signature(signature):
            groups["short_exit"] = True
        # Refill orders are still allowed from persisted runtime state to bridge short exchange propagation gaps.
        if "REFILL_LONG" in signature or "REFILL_SHORT" in signature:
            groups["refill"] = True
    return groups, summary


def fetch_positions(order_manager: BybitOrderManager, symbol: str, category: str) -> tuple[float, float]:
    long_qty = 0.0
    short_qty = 0.0
    positions = order_manager.fetch_positions(symbol=symbol, category=category)
    for pos in positions:
        try:
            size = float(pos.get("size") or 0)
        except (TypeError, ValueError):
            continue
        if size <= 0:
            continue
        side = str(pos.get("side") or "").capitalize()
        if side == "Buy":
            long_qty = max(long_qty, size)
        elif side == "Sell":
            short_qty = max(short_qty, size)
    return long_qty, short_qty


def kill_bot_process(bot_name: str, logger: logging.Logger, dry_run: bool) -> dict[str, Any]:
    if dry_run:
        return {"status": "dry-run"}
    if not STOP_SCRIPT.exists():
        logger.warning("Stop script missing: %s", STOP_SCRIPT)
        return {"status": "stop_script_missing"}
    logger.info("Invoking stop_with_cleanup for %s", bot_name)
    try:
        process = subprocess.run(
            [str(STOP_SCRIPT), bot_name],
            capture_output=True,
            text=True,
            check=False,
        )
        return {
            "status": "success" if process.returncode == 0 else "failed",
            "returncode": process.returncode,
            "stdout": process.stdout.strip(),
            "stderr": process.stderr.strip(),
        }
    except Exception as exc:
        logger.exception("Failed to kill %s: %s", bot_name, exc)
        return {"status": "exception", "error": str(exc)}


def log_safety_event(
    logger: logging.Logger,
    profile_name: str,
    bot_name: str,
    symbol: str,
    long_qty: float,
    short_qty: float,
    orders: list[dict[str, Any]],
    missing_groups: list[str],
    actions: list[str],
    dry_run: bool,
    results: dict[str, Any],
) -> None:
        event = {
            "timestamp": datetime.now().astimezone().isoformat(),
            "profile": profile_name,
            "bot_name": bot_name,
            "symbol": symbol,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "missing_groups": missing_groups,
            "open_orders": orders,
            "actions": actions,
            "dry_run": dry_run,
            "outcome": results,
        }
        logger.warning("safety_event %s", json.dumps(event, ensure_ascii=False))


def handle_profile(
    profile_name: str, data: dict[str, Any], logger: logging.Logger, dry_run: bool
) -> None:
    api_key = (data.get("api_key") or "").strip()
    secret_key = (data.get("secret_key") or "").strip()
    if not api_key or not secret_key:
        return
    bot_name = profile_name.lower()
    if not _validate_runner_process(bot_name, logger):
        return
    resolved = resolve_bot_metadata(bot_name, logger)
    if not resolved:
        return
    config_symbol, category = resolved
    runtime_state_payload = load_bot_runtime_state(bot_name, logger)
    strategy_state = runtime_state_payload.get("strategy_state") or {}
    persisted_active_orders = runtime_state_payload.get("active_orders") or []
    status_payload = _load_bot_status(bot_name, logger)
    state_active = _strategy_state_looks_active(strategy_state, persisted_active_orders)
    status_inactive = _status_clearly_inactive(status_payload)
    top_level_symbol = strategy_state.get("symbol")
    cycle_state = strategy_state.get("cycle_state") or {}
    cycle_state_symbol = cycle_state.get("symbol") if isinstance(cycle_state, Mapping) else None
    bot_state = str(strategy_state.get("bot_state") or "").upper()
    if _normalize_symbol_candidate(config_symbol) and _normalize_symbol_candidate(cycle_state_symbol):
        if _normalize_symbol_candidate(config_symbol) != _normalize_symbol_candidate(cycle_state_symbol):
            logger.info(
                "watchdog_symbol_mismatch_config_vs_state bot=%s config_symbol=%s cycle_state_symbol=%s",
                bot_name,
                config_symbol,
                cycle_state_symbol,
            )
    symbol_candidates = _build_symbol_candidates(
        config_symbol,
        strategy_state,
        status_payload,
        persisted_active_orders,
    )

    # Root-state symbol can be outside strategy_state depending on how the runtime state was written.
    # Prefer it before config_symbol so a stale reserved/config symbol does not hide the active trade.
    root_state_symbol = _normalize_symbol_candidate(runtime_state_payload.get("symbol"))
    if root_state_symbol:
        symbol_candidates = [("runtime_state.symbol", root_state_symbol)] + [
            item for item in symbol_candidates if item[1] != root_state_symbol
        ]

    order_manager = BybitOrderManager(api_key, secret_key)
    detected_symbol, long_qty, short_qty = detect_active_symbol_and_qty(
        order_manager, config_symbol, category
    )
    has_detected_position = long_qty > 0 or short_qty > 0
    symbol_resolution_source = "exchange_detected" if has_detected_position else None
    probed_symbol_results: list[dict[str, Any]] = []

    # Only accept detect_active_symbol_and_qty when it found an actual position.
    # If it merely echoed config_symbol with 0/0 qty, continue probing state-derived candidates.
    if not has_detected_position:
        (
            resolved_symbol,
            resolved_long_qty,
            resolved_short_qty,
            resolved_source,
            probed_symbol_results,
        ) = _probe_symbol_candidates(order_manager, category, symbol_candidates)
        if resolved_symbol:
            detected_symbol = resolved_symbol
            long_qty = resolved_long_qty
            short_qty = resolved_short_qty
            symbol_resolution_source = resolved_source
            if resolved_source and resolved_source != "config_symbol":
                logger.info(
                    "watchdog_position_resolved_from_state_symbol bot=%s resolved_symbol=%s source=%s config_symbol=%s cycle_state_symbol=%s long_qty=%s short_qty=%s",
                    bot_name,
                    resolved_symbol,
                    resolved_source,
                    config_symbol,
                    cycle_state_symbol,
                    long_qty,
                    short_qty,
                )
    symbol = detected_symbol or config_symbol
    all_candidate_symbols_flat = bool(probed_symbol_results) and all(
        float(item.get("long_qty") or 0.0) <= 0.0 and float(item.get("short_qty") or 0.0) <= 0.0
        for item in probed_symbol_results
    )
    write_debug_event(
        logger,
        "profile_check_started",
        {
            "profile_name": profile_name,
            "bot_name": bot_name,
            "resolved_symbol": config_symbol,
            "symbol_candidates": [symbol for _, symbol in symbol_candidates],
            "symbol_resolution_source": symbol_resolution_source,
            "category": category,
        },
    )
    if not detected_symbol:
        write_debug_event(
            logger,
            "positions_fetched",
            {
                "profile_name": profile_name,
                "bot_name": bot_name,
                "symbol": symbol,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "has_position": False,
            },
        )
        write_debug_event(
            logger,
            "profile_skipped_no_position",
            {
                "profile_name": profile_name,
                "bot_name": bot_name,
                "symbol": symbol,
            },
        )
        logger.info(
            "watchdog_profile_skipped_no_position bot=%s symbol=%s long_qty=%s short_qty=%s state_active=%s status_inactive=%s state_path=%s",
            bot_name,
            symbol,
            long_qty,
            short_qty,
            state_active,
            status_inactive,
            runtime_state_payload.get("path"),
        )
        if cycle_state_symbol:
            logger.info(
                "watchdog_cycle_state_symbol_available_but_no_exchange_position bot=%s config_symbol=%s cycle_state_symbol=%s long_qty=%s short_qty=%s",
                bot_name,
                config_symbol,
                cycle_state_symbol,
                long_qty,
                short_qty,
            )
        if status_inactive and state_active:
            logger.warning(
                "watchdog_stale_active_state_without_exchange_position bot=%s state_path=%s bot_state=%s initial_entry_submitted=%s initial_structure_built=%s top_level_symbol=%s cycle_state_symbol=%s",
                bot_name,
                runtime_state_payload.get("path"),
                bot_state,
                bool(strategy_state.get("initial_entry_submitted")),
                bool(strategy_state.get("initial_structure_built")),
                top_level_symbol,
                cycle_state_symbol,
            )
            if all_candidate_symbols_flat:
                _cleanup_flat_runtime_state(bot_name, logger, runtime_state_payload)
        return
    write_debug_event(
        logger,
        "positions_fetched",
        {
            "profile_name": profile_name,
            "bot_name": bot_name,
            "symbol": symbol,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "has_position": long_qty > 0 or short_qty > 0,
        },
    )
    has_position = long_qty > 0 or short_qty > 0
    if not has_position:
        write_debug_event(
            logger,
            "profile_skipped_no_position",
            {
                "profile_name": profile_name,
                "bot_name": bot_name,
                "symbol": symbol,
            },
        )
        logger.info(
            "watchdog_profile_skipped_no_position bot=%s symbol=%s long_qty=%s short_qty=%s state_active=%s status_inactive=%s state_path=%s",
            bot_name,
            symbol,
            long_qty,
            short_qty,
            state_active,
            status_inactive,
            runtime_state_payload.get("path"),
        )
        if cycle_state_symbol:
            logger.info(
                "watchdog_cycle_state_symbol_available_but_no_exchange_position bot=%s config_symbol=%s cycle_state_symbol=%s long_qty=%s short_qty=%s",
                bot_name,
                config_symbol,
                cycle_state_symbol,
                long_qty,
                short_qty,
            )
        if status_inactive and state_active:
            logger.warning(
                "watchdog_stale_active_state_without_exchange_position bot=%s state_path=%s bot_state=%s initial_entry_submitted=%s initial_structure_built=%s top_level_symbol=%s cycle_state_symbol=%s",
                bot_name,
                runtime_state_payload.get("path"),
                bot_state,
                bool(strategy_state.get("initial_entry_submitted")),
                bool(strategy_state.get("initial_structure_built")),
                top_level_symbol,
                cycle_state_symbol,
            )
            if all_candidate_symbols_flat:
                _cleanup_flat_runtime_state(bot_name, logger, runtime_state_payload)
        return

    has_position = long_qty > 0 or short_qty > 0
    order_manager = BybitOrderManager(api_key, secret_key)

    successful_orders: list[dict[str, Any]] = []
    groups_present: dict[str, bool] = {"long_exit": False, "short_exit": False, "cycle": False, "refill": False}
    fetched_once = False
    missing_groups: list[str] = []
    required_groups = required_groups_for_position(long_qty, short_qty)
    logged_refill_pending_tolerated = False

    for attempt_idx, delay in enumerate(RETRY_DELAYS):
        if attempt_idx > 0:
            time.sleep(delay)
        orders = order_manager.fetch_open_orders(symbol=symbol, category=category)
        if orders is None:
            logger.warning("Failed to fetch orders for %s (%s)", profile_name, symbol)
            continue
        fetched_once = True
        runtime_state_payload = load_bot_runtime_state(bot_name, logger)
        strategy_state = runtime_state_payload.get("strategy_state") or {}
        persisted_active_orders = runtime_state_payload.get("active_orders") or []
        groups_present, successful_orders = classify_order_groups(orders, persisted_active_orders)
        required_groups = required_groups_for_position(long_qty, short_qty)
        bot_state = str(strategy_state.get("bot_state") or "").upper()
        refill_pending = bot_state == "REFILL_PENDING" or bool(strategy_state.get("refill_pending"))
        refill_in_progress = bool(strategy_state.get("refill_in_progress"))
        refill_state = strategy_state.get("refill_state") or {}
        if refill_pending:
            required_groups = [name for name in required_groups if name != "cycle"]
            if refill_in_progress:
                required_groups.append("refill")
                if not groups_present.get("refill"):
                    logger.warning(
                        "safety_refill_in_progress_without_orders bot=%s symbol=%s attempt=%s refill_state=%s",
                        bot_name,
                        symbol,
                        attempt_idx + 1,
                        refill_state,
                    )
            elif not logged_refill_pending_tolerated:
                logger.info(
                    "safety_refill_pending_cycle_gap_tolerated bot=%s symbol=%s refill_state=%s",
                    bot_name,
                    symbol,
                    refill_state,
                )
                logged_refill_pending_tolerated = True
        missing_groups = [name for name in required_groups if not groups_present.get(name)]
        write_debug_event(
            logger,
            "order_group_check",
            {
                "profile_name": profile_name,
                "bot_name": bot_name,
                "symbol": symbol,
                "attempt": attempt_idx + 1,
                "delay_before_attempt": RETRY_DELAYS[attempt_idx],
                "groups_present": groups_present,
                "required_groups": required_groups,
                "missing_groups": missing_groups,
                "open_orders_summary": successful_orders,
                "bot_state": bot_state,
                "refill_pending": refill_pending,
                "refill_in_progress": refill_in_progress,
                "refill_state": refill_state,
            },
        )
        if not missing_groups:
            write_debug_event(
                logger,
                "profile_ok_all_required_orders_present",
                {
                    "profile_name": profile_name,
                    "bot_name": bot_name,
                    "symbol": symbol,
                },
            )
            return

        if missing_groups and attempt_idx < len(RETRY_DELAYS) - 1:
            write_debug_event(
                logger,
                "waiting_for_missing_orders",
                {
                    "profile_name": profile_name,
                    "bot_name": bot_name,
                    "symbol": symbol,
                    "next_attempt": attempt_idx + 2,
                    "delay": RETRY_DELAYS[attempt_idx + 1],
                },
            )
            continue

    if not fetched_once:
        logger.warning("Unable to fetch orders for %s; skipping safety action", profile_name)
        return

    write_debug_event(
        logger,
        "safety_action_required",
        {
            "profile_name": profile_name,
            "bot_name": bot_name,
            "symbol": symbol,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "groups_present": groups_present,
            "required_groups": required_groups,
            "missing_groups": missing_groups,
            "open_orders_summary": successful_orders,
            "dry_run": dry_run,
        },
    )
    logger.warning(
        "safety_alert missing groups %s for %s symbol=%s long=%s short=%s",
        missing_groups,
        profile_name,
        symbol,
        long_qty,
        short_qty,
    )

    actions: list[str] = []
    results: dict[str, Any] = {}
    actions.append("cancel_orders")
    if dry_run:
        results["cancel_orders"] = "dry-run"
    else:
        if hlm_live_active_for_symbol(symbol):
            scoped = cancel_open_orders_preserving_hlm(
                order_manager, symbol=symbol, category=category
            )
            canceled = scoped.get("ok")
            results["cancel_orders"] = "success" if canceled else "failed"
            results["cancel_scope"] = scoped
        else:
            canceled = order_manager.cancel_all_orders(symbol=symbol, category=category)
            results["cancel_orders"] = "success" if canceled else "failed"
    write_debug_event(
        logger,
        "safety_action_result",
        {
            "action": "cancel_orders",
            "result": results["cancel_orders"],
            "profile_name": profile_name,
            "bot_name": bot_name,
            "symbol": symbol,
        },
    )

    actions.append("stop_with_cleanup")
    results["stop_with_cleanup"] = kill_bot_process(bot_name, logger, dry_run)
    write_debug_event(
        logger,
        "safety_action_result",
        {
            "action": "stop_with_cleanup",
            "result": results["stop_with_cleanup"],
            "profile_name": profile_name,
            "bot_name": bot_name,
            "symbol": symbol,
        },
    )

    log_safety_event(
        logger,
        profile_name,
        bot_name,
        symbol,
        long_qty,
        short_qty,
        successful_orders,
        missing_groups,
        actions,
        dry_run,
        results,
    )


def main() -> None:
    args = parse_args()
    logger = setup_logger()
    if not args.once and not args.loop:
        args.once = True

    first_iteration = True
    while True:
        if first_iteration or args.loop:
            accounts = load_profile_accounts(logger)
            write_debug_event(
                logger,
                "watchdog_iteration_started",
                {
                    "dry_run": args.dry_run,
                    "mode": "loop" if args.loop else "once",
                    "interval": args.interval,
                    "account_count": len(accounts),
                },
            )
            for profile_name, data in accounts.items():
                try:
                    handle_profile(profile_name, data, logger, args.dry_run)
                except Exception as exc:
                    logger.exception("Safety watchdog failed for %s: %s", profile_name, exc)
            first_iteration = False
        if args.once and not args.loop:
            break
        if not args.loop:
            break
        time.sleep(max(1, args.interval))


if __name__ == "__main__":
    main()
