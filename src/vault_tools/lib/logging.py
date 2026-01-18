"""Logging configuration with structlog."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import structlog

# Type alias for structlog logger that supports standard log methods
# We use Any because structlog's typing doesn't fully capture the runtime behavior
Logger = Any


class LazyLogger:
    """Lazy logger proxy that defers to current structlog configuration.

    This solves the problem where module-level loggers (created at import time)
    would be bound to structlog's default processors before configure_logging()
    is called. By deferring to structlog.get_logger() at log time, we ensure
    the logger always uses the current configuration including quiet mode.
    """

    def __init__(self, name: str | None = None) -> None:
        self._name = name

    def _get_logger(self) -> Any:
        """Get a fresh logger with current configuration."""
        logger = structlog.get_logger()
        if self._name:
            logger = logger.bind(logger_name=self._name)
        return logger

    def debug(self, *args: Any, **kwargs: Any) -> Any:
        return self._get_logger().debug(*args, **kwargs)

    def info(self, *args: Any, **kwargs: Any) -> Any:
        return self._get_logger().info(*args, **kwargs)

    def warning(self, *args: Any, **kwargs: Any) -> Any:
        return self._get_logger().warning(*args, **kwargs)

    def error(self, *args: Any, **kwargs: Any) -> Any:
        return self._get_logger().error(*args, **kwargs)

    def critical(self, *args: Any, **kwargs: Any) -> Any:
        return self._get_logger().critical(*args, **kwargs)

    def exception(self, *args: Any, **kwargs: Any) -> Any:
        return self._get_logger().exception(*args, **kwargs)

    def bind(self, **kwargs: Any) -> LazyLogger:
        """Create a new LazyLogger with additional bound context."""
        # For bind, we create a wrapper that adds context at log time
        return _BoundLazyLogger(self._name, kwargs)


class _BoundLazyLogger(LazyLogger):
    """LazyLogger with pre-bound context."""

    def __init__(self, name: str | None, context: dict[str, Any]) -> None:
        super().__init__(name)
        self._context = context

    def _get_logger(self) -> Any:
        """Get a fresh logger with current configuration and bound context."""
        logger = super()._get_logger()
        return logger.bind(**self._context)

    def bind(self, **kwargs: Any) -> LazyLogger:
        """Create a new LazyLogger with merged context."""
        merged = {**self._context, **kwargs}
        return _BoundLazyLogger(self._name, merged)


# Global quiet mode flag - checked by the drop processor
_quiet_mode = False


def _drop_if_quiet(
    logger: Any, method_name: str, event_dict: structlog.typing.EventDict
) -> structlog.typing.EventDict:
    """Processor that drops all non-critical logs in quiet mode."""
    if _quiet_mode and method_name not in ("critical", "exception"):
        raise structlog.DropEvent
    return event_dict


def set_quiet_mode(quiet: bool) -> None:
    """Enable or disable quiet mode (suppresses all non-critical logs).

    Args:
        quiet: If True, suppress all logs except critical/exception.
    """
    global _quiet_mode
    _quiet_mode = quiet


def configure_logging(
    verbose: bool = False,
    log_file: Path | None = None,
    *,
    quiet: bool = False,
    json_output: bool = False,
) -> None:
    """
    Configure structlog for logging.

    Args:
        verbose: If True, show debug-level logs (more detailed output).
        log_file: Optional path to write logs to.
        quiet: If True, suppress all logging except critical errors.
               Used for --json output modes.
        json_output: If True, use JSON renderer instead of console renderer.
    """
    # Set global quiet mode flag
    set_quiet_mode(quiet)

    processors: list[structlog.typing.Processor] = [
        _drop_if_quiet,  # Must be first to drop early
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if json_output:
        processors.append(structlog.processors.JSONRenderer())
    else:
        processors.append(
            structlog.dev.ConsoleRenderer(
                colors=True,
                exception_formatter=structlog.dev.plain_traceback,
            )
        )

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(0),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,  # Allow reconfiguration (e.g., for --json mode)
    )


def get_logger(name: str | None = None) -> Logger:
    """
    Get a logger instance.

    Returns a LazyLogger that defers to structlog's current configuration
    at log time. This allows module-level loggers to respect configuration
    changes (like quiet mode) even though they're created at import time.

    Args:
        name: Optional name for the logger (e.g., module name).

    Returns:
        A LazyLogger instance with debug/info/warning/error methods.
    """
    return LazyLogger(name)
