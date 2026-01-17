"""Data models for vault-tools."""

from vault_tools.models.chunk import Chunk, ChunkType, EmbeddingResult
from vault_tools.models.document import Document, Section
from vault_tools.models.frontmatter import (
    BaseFrontmatter,
    DailyNoteFrontmatter,
    EreignisFrontmatter,
    GeschehnisFrontmatter,
    Gewohnheiten,
    TodoFrontmatter,
    TodoPrioritaet,
    TodoStatus,
    get_frontmatter_schema,
    validate_frontmatter,
)

__all__ = [
    # Document
    "Document",
    "Section",
    # Chunk
    "Chunk",
    "ChunkType",
    "EmbeddingResult",
    # Frontmatter
    "BaseFrontmatter",
    "TodoFrontmatter",
    "TodoStatus",
    "TodoPrioritaet",
    "EreignisFrontmatter",
    "GeschehnisFrontmatter",
    "DailyNoteFrontmatter",
    "Gewohnheiten",
    "get_frontmatter_schema",
    "validate_frontmatter",
]
