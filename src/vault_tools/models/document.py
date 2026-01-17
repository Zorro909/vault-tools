"""Document model for vault-tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vault_tools.models.frontmatter import BaseFrontmatter


@dataclass
class Section:
    """A section within a document, identified by heading."""

    heading: str
    """The heading text (without # prefix)."""

    level: int
    """Heading level (1-6)."""

    content: str
    """Content of the section (excluding heading line)."""

    start_line: int
    """Starting line number in the document."""

    end_line: int
    """Ending line number in the document."""


@dataclass
class Document:
    """
    Represents a parsed Markdown document from the vault.

    This is the primary data structure for documents in the vault,
    containing both metadata (frontmatter) and content.
    """

    id: str
    """Unique identifier (typically path without extension, e.g., 'todos/aufgabe')."""

    path: Path
    """Relative path to the document within the vault."""

    doc_type: str
    """Document type: todo, ereignis, geschehnis, taegliche-notiz."""

    title: str
    """Document title (extracted from first heading or filename)."""

    content: str
    """Full content of the document (body without frontmatter, dataview removed)."""

    raw_content: str
    """Original raw content including frontmatter."""

    frontmatter: BaseFrontmatter | None = None
    """Parsed and validated frontmatter."""

    frontmatter_raw: dict[str, object] = field(default_factory=dict)
    """Raw frontmatter dictionary before validation."""

    links: list[str] = field(default_factory=list)
    """List of wikilinks found in the document."""

    sections: list[Section] = field(default_factory=list)
    """Document sections split by headings."""

    token_count: int = 0
    """Approximate token count for the content."""

    file_mtime: datetime | None = None
    """File modification time."""

    indexed_at: datetime | None = None
    """When the document was indexed."""

    @property
    def has_frontmatter(self) -> bool:
        """Check if document has frontmatter."""
        return self.frontmatter is not None

    @property
    def should_dual_chunk(self) -> bool:
        """
        Check if document should use dual chunking strategy.

        Documents with more than 400 tokens should be chunked both
        as a whole document and by sections.
        """
        return self.token_count > 400

    def get_frontmatter_value(self, key: str, default: object = None) -> object:
        """
        Get a value from frontmatter by key.

        Args:
            key: The frontmatter key
            default: Default value if key not found

        Returns:
            The value from frontmatter or default
        """
        if self.frontmatter is None:
            return self.frontmatter_raw.get(key, default)

        if hasattr(self.frontmatter, key):
            return getattr(self.frontmatter, key)

        # Check model extra fields
        model_extra = getattr(self.frontmatter, "model_extra", None)
        if model_extra is not None and isinstance(model_extra, dict):
            return model_extra.get(key, default)

        return default

    def to_dict(self) -> dict[str, object]:
        """
        Convert document to dictionary for serialization.

        Returns:
            Dictionary representation of the document
        """
        result: dict[str, object] = {
            "id": self.id,
            "path": str(self.path),
            "doc_type": self.doc_type,
            "title": self.title,
            "content": self.content,
            "links": self.links,
            "token_count": self.token_count,
        }

        if self.frontmatter:
            result["frontmatter"] = self.frontmatter.model_dump()
        elif self.frontmatter_raw:
            result["frontmatter"] = self.frontmatter_raw

        if self.file_mtime:
            result["file_mtime"] = self.file_mtime.isoformat()

        if self.indexed_at:
            result["indexed_at"] = self.indexed_at.isoformat()

        return result

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> Document:
        """
        Create a Document from a dictionary.

        Note: This creates a document without validated frontmatter.
        Use the parser for full document creation with validation.

        Args:
            data: Dictionary with document data

        Returns:
            Document instance
        """
        from datetime import datetime as dt

        file_mtime = None
        if "file_mtime" in data and data["file_mtime"]:
            mtime_val = data["file_mtime"]
            if isinstance(mtime_val, str):
                file_mtime = dt.fromisoformat(mtime_val)

        indexed_at = None
        if "indexed_at" in data and data["indexed_at"]:
            indexed_val = data["indexed_at"]
            if isinstance(indexed_val, str):
                indexed_at = dt.fromisoformat(indexed_val)

        frontmatter_data = data.get("frontmatter", {})
        frontmatter_dict = frontmatter_data if isinstance(frontmatter_data, dict) else {}

        links_data = data.get("links", [])
        links_list = list(links_data) if isinstance(links_data, list) else []

        token_count_raw = data.get("token_count", 0)
        if isinstance(token_count_raw, int):
            token_count = token_count_raw
        elif isinstance(token_count_raw, str):
            token_count = int(token_count_raw) if token_count_raw else 0
        else:
            token_count = 0

        return cls(
            id=str(data["id"]),
            path=Path(str(data["path"])),
            doc_type=str(data["doc_type"]),
            title=str(data["title"]),
            content=str(data["content"]),
            raw_content=str(data.get("raw_content", data["content"])),
            frontmatter_raw=frontmatter_dict,
            links=links_list,
            token_count=token_count,
            file_mtime=file_mtime,
            indexed_at=indexed_at,
        )
