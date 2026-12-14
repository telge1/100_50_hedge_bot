"""Configure shared logging (idempotent)."""

from __future__ import annotations

import atexit
import logging
import logging.handlers
import queue
import threading
import time
from pathlib import Path

from .components import ComponentId
from .config import ObservabilityConfig, load_observability_config
from .retention import (
    start_diagnostic_log_retention_scheduler,
    stop_diagnostic_log_retention_scheduler,
)
from .formatting import StructuredJsonFormatter
from .queue_stats import record_dropped_events
from .routing import logger_name

_configured = False
_lock = threading.Lock()
_listener: logging.handlers.QueueListener | None = None
_atexit_registered = False

_SHUTDOWN_QUEUE_PUT_TIMEOUT_S = 5.0


class _ComponentLogFilter(logging.Filter):
    def __init__(self, component: ComponentId) -> None:
        super().__init__()
        self._component = component
        self._prefix = logger_name(component)

    def filter(self, record: logging.LogRecord) -> bool:
        if self._component == ComponentId.GLOBAL:
            return record.name.startswith("hlm.")
        if self._component == ComponentId.GLOBAL_ERROR:
            return record.levelno >= logging.ERROR and record.name.startswith("hlm.")
        return record.name == self._prefix or record.name.startswith(f"{self._prefix}.")


class _BoundedQueue:
    """Bounded queue for diagnostics; drops on ``put_nowait`` except shutdown ``None``."""

    def __init__(self, maxsize: int) -> None:
        self._inner = queue.Queue(maxsize=maxsize)

    def put_nowait(self, item: object) -> None:
        try:
            self._inner.put_nowait(item)
        except queue.Full:
            if item is None:
                self._admit_shutdown_sentinel()
                return
            record_dropped_events(1)

    def put(self, item: object, block: bool = True, timeout: float | None = None) -> None:
        if block:
            self._inner.put(item, block=True, timeout=timeout)
        else:
            self.put_nowait(item)

    def get(self, block: bool = True, timeout: float | None = None) -> object:
        return self._inner.get(block=block, timeout=timeout)

    def get_nowait(self) -> object:
        return self._inner.get_nowait()

    def qsize(self) -> int:
        return self._inner.qsize()

    def empty(self) -> bool:
        return self._inner.empty()

    def full(self) -> bool:
        return self._inner.full()

    def _admit_shutdown_sentinel(self) -> None:
        """Make room for shutdown sentinel; evict diagnostics; bounded blocking put."""
        dropped = 0
        while self._inner.full():
            try:
                evicted = self._inner.get_nowait()
            except queue.Empty:
                break
            if evicted is not None:
                dropped += 1
        if dropped:
            record_dropped_events(dropped)
        try:
            self._inner.put(None, block=True, timeout=_SHUTDOWN_QUEUE_PUT_TIMEOUT_S)
        except queue.Full as exc:
            raise queue.Full("shutdown sentinel not admitted within timeout") from exc


def _file_handler(
    path: Path,
    cfg: ObservabilityConfig,
    level: int,
    *,
    component: ComponentId,
) -> logging.Handler:
    path.parent.mkdir(parents=True, exist_ok=True)
    max_bytes, backup_count = cfg.rotation_for(component)
    handler: logging.Handler = logging.handlers.RotatingFileHandler(
        path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    handler.setFormatter(StructuredJsonFormatter())
    handler.setLevel(level)
    return handler


def _level_for(component: ComponentId, cfg: ObservabilityConfig) -> int:
    name = component.value
    level_name = cfg.component_levels.get(name, cfg.default_level)
    return getattr(logging, level_name, logging.INFO)


def _close_handlers(handlers: tuple[logging.Handler, ...] | list[logging.Handler]) -> None:
    for handler in handlers:
        try:
            handler.flush()
        except Exception:
            pass
        try:
            handler.close()
        except Exception:
            pass


def _wait_queue_drain(log_queue: object, *, timeout_s: float = 2.0) -> None:
    deadline = time.monotonic() + timeout_s
    while log_queue.qsize() > 0 and time.monotonic() < deadline:
        time.sleep(0.005)


def _stop_listener_unlocked() -> None:
    global _listener
    listener = _listener
    _listener = None
    if listener is None:
        return
    log_queue = getattr(listener, "queue", None)
    if log_queue is not None:
        _wait_queue_drain(log_queue)
    try:
        listener.stop()
    except Exception:
        pass
    thread = getattr(listener, "_thread", None)
    if thread is not None and thread.is_alive():
        thread.join(timeout=0.25)
    _close_handlers(getattr(listener, "handlers", ()) or ())


def _register_atexit_once() -> None:
    global _atexit_registered
    if not _atexit_registered:
        atexit.register(shutdown_observability)
        _atexit_registered = True


def listener_thread_count() -> int:
    """Active ``QueueListener`` worker threads owned by this module (testing/diagnostics)."""
    with _lock:
        listener = _listener
    if listener is None:
        return 0
    thread = getattr(listener, "_thread", None)
    return 1 if thread is not None and thread.is_alive() else 0


def configure_observability(cfg: ObservabilityConfig | None = None, *, force: bool = False) -> ObservabilityConfig:
    global _configured, _listener
    with _lock:
        if _configured and not force:
            return load_observability_config()

        _stop_listener_unlocked()
        stop_diagnostic_log_retention_scheduler()

        resolved = cfg or load_observability_config()
        root = logging.getLogger("hlm")
        root.setLevel(logging.DEBUG)
        root.handlers.clear()

        log_queue: _BoundedQueue = _BoundedQueue(resolved.queue_maxsize)
        queue_handler = logging.handlers.QueueHandler(log_queue)
        root.addHandler(queue_handler)

        handlers: list[logging.Handler] = []
        new_listener: logging.handlers.QueueListener | None = None
        try:
            if resolved.enable_files:
                resolved.log_root.mkdir(parents=True, exist_ok=True)
                for component in ComponentId:
                    lvl = _level_for(component, resolved)
                    path = resolved.log_path_for(component)
                    fh = _file_handler(path, resolved, lvl, component=component)
                    fh.addFilter(_ComponentLogFilter(component))
                    comp_logger = logging.getLogger(logger_name(component))
                    comp_logger.handlers.clear()
                    comp_logger.propagate = True
                    comp_logger.setLevel(lvl)
                    if component == ComponentId.GLOBAL_ERROR:
                        fh.setLevel(logging.ERROR)
                    handlers.append(fh)
            else:
                stream = logging.StreamHandler()
                stream.setFormatter(StructuredJsonFormatter())
                handlers.append(stream)

            new_listener = logging.handlers.QueueListener(log_queue, *handlers, respect_handler_level=True)
            new_listener.start()
            _listener = new_listener
            _register_atexit_once()
            if resolved.enable_files:
                start_diagnostic_log_retention_scheduler(
                    resolved.log_root,
                    max_age_days=resolved.retention_days,
                    enabled=resolved.retention_enabled,
                    interval_sec=resolved.retention_interval_sec,
                )
            _configured = True
            return resolved
        except Exception:
            if new_listener is not None:
                try:
                    new_listener.stop()
                except Exception:
                    pass
            _close_handlers(handlers)
            root.handlers.clear()
            _listener = None
            _configured = False
            raise


def shutdown_observability() -> None:
    global _configured
    with _lock:
        stop_diagnostic_log_retention_scheduler()
        _stop_listener_unlocked()
        logging.getLogger("hlm").handlers.clear()
        _configured = False


def is_configured() -> bool:
    return _configured