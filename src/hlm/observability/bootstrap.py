"""Configure shared logging (idempotent)."""

from __future__ import annotations

import atexit
import logging
import logging.handlers
import queue
import threading
from pathlib import Path

from .components import ComponentId
from .config import ObservabilityConfig, load_observability_config
from .formatting import StructuredJsonFormatter
from .queue_stats import record_dropped_events
from .routing import logger_name

_configured = False
_lock = threading.Lock()
_listener: logging.handlers.QueueListener | None = None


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


class _BoundedQueue(queue.Queue):
    def __init__(self, maxsize: int) -> None:
        super().__init__(maxsize=maxsize)

    def put_nowait(self, item: object) -> None:  # type: ignore[override]
        try:
            super().put_nowait(item)
        except queue.Full:
            record_dropped_events(1)


def _file_handler(path: Path, cfg: ObservabilityConfig, level: int) -> logging.Handler:
    path.parent.mkdir(parents=True, exist_ok=True)
    handler: logging.Handler = logging.handlers.RotatingFileHandler(
        path,
        maxBytes=cfg.rotation_max_bytes,
        backupCount=cfg.rotation_backup_count,
        encoding="utf-8",
    )
    handler.setFormatter(StructuredJsonFormatter())
    handler.setLevel(level)
    return handler


def _level_for(component: ComponentId, cfg: ObservabilityConfig) -> int:
    name = component.value
    level_name = cfg.component_levels.get(name, cfg.default_level)
    return getattr(logging, level_name, logging.INFO)


def configure_observability(cfg: ObservabilityConfig | None = None, *, force: bool = False) -> ObservabilityConfig:
    global _configured, _listener
    with _lock:
        if _configured and not force:
            return load_observability_config()
        resolved = cfg or load_observability_config()
        root = logging.getLogger("hlm")
        root.setLevel(logging.DEBUG)
        root.handlers.clear()

        log_queue: queue.Queue[logging.LogRecord] = _BoundedQueue(resolved.queue_maxsize)
        queue_handler = logging.handlers.QueueHandler(log_queue)
        root.addHandler(queue_handler)

        handlers: list[logging.Handler] = []
        if resolved.enable_files:
            resolved.log_root.mkdir(parents=True, exist_ok=True)
            for component in ComponentId:
                lvl = _level_for(component, resolved)
                path = resolved.log_path_for(component)
                fh = _file_handler(path, resolved, lvl)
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

        _listener = logging.handlers.QueueListener(log_queue, *handlers, respect_handler_level=True)
        _listener.start()
        atexit.register(shutdown_observability)
        _configured = True
        return resolved


def shutdown_observability() -> None:
    global _listener, _configured
    with _lock:
        if _listener is not None:
            _listener.stop()
            _listener = None
        _configured = False


def is_configured() -> bool:
    return _configured