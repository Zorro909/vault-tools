"""Exception hierarchy for vault-tools."""

from pathlib import Path
from typing import Any


class VaultToolsError(Exception):
    """Base exception for all vault-tools errors."""

    pass


class ParseError(VaultToolsError):
    """Error when parsing a Markdown file."""

    def __init__(self, path: Path, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"Parse error in {path}: {reason}")


class ValidationError(VaultToolsError):
    """Error during data validation (frontmatter, config)."""

    def __init__(self, field: str, value: Any, reason: str) -> None:
        self.field = field
        self.value = value
        self.reason = reason
        super().__init__(f"Validation error for '{field}': {reason}")


class EmbeddingError(VaultToolsError):
    """Error during embedding generation."""

    pass


class StorageError(VaultToolsError):
    """Error during database operations."""

    pass


class ConfigError(VaultToolsError):
    """Error during configuration loading."""

    pass


class DocumentNotFoundError(VaultToolsError):
    """Error when a document is not found."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path) if isinstance(path, str) else path
        super().__init__(f"Document not found: {path}")


class IndexingError(VaultToolsError):
    """Error during indexing operations."""

    pass


# Backwards compatibility alias (deprecated)
IndexError = IndexingError


class SearchError(VaultToolsError):
    """Error during search operations."""

    pass


class DaemonError(VaultToolsError):
    """Base error for embedding daemon operations."""

    pass


class DaemonConnectionError(DaemonError):
    """Error connecting to the embedding daemon."""

    pass


class DaemonVersionMismatchError(DaemonError):
    """Daemon version does not match current code version."""

    def __init__(self, daemon_version: str, code_version: str) -> None:
        self.daemon_version = daemon_version
        self.code_version = code_version
        super().__init__(
            f"Daemon version mismatch: daemon={daemon_version[:12]}..., code={code_version[:12]}..."
        )
