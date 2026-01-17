"""Logging configuration with structlog."""

from pathlib import Path
from typing import Any

import structlog


# Type alias for structlog logger that supports standard log methods
# We use Any because structlog's typing doesn't fully capture the runtime behavior
Logger = Any


def configure_logging(verbose: bool = False, log_file: Path | None = None) -> None:
    """
    Configure structlog for JSON logging.

    Args:
        verbose: If True, use console renderer for human-readable output.
        log_file: Optional path to write logs to.
    """
    processors: list[structlog.typing.Processor] = [
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if verbose:
        processors.append(
            structlog.dev.ConsoleRenderer(
                colors=True,
                exception_formatter=structlog.dev.plain_traceback,
            )
        )
    else:
        processors.append(structlog.processors.JSONRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(0),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> Logger:
    """
    Get a logger instance.

    Args:
        name: Optional name for the logger (e.g., module name).

    Returns:
        A bound logger instance with debug/info/warning/error methods.
    """
    logger: Logger = structlog.get_logger()
    if name:
        logger = logger.bind(logger_name=name)
    return logger
