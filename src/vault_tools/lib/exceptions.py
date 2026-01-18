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


class IndexError(VaultToolsError):
    """Error during indexing operations."""

    pass


class SearchError(VaultToolsError):
    """Error during search operations."""

    pass
