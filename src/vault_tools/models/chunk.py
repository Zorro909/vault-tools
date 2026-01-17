"""Chunk model for vault-tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import numpy as np
import numpy.typing as npt


class ChunkType(str, Enum):
    """Type of chunk."""

    DOCUMENT = "document"
    """Chunk representing the entire document."""

    SECTION = "section"
    """Chunk representing a specific section."""


@dataclass
class Chunk:
    """
    Represents a chunk of text for embedding and search.

    Chunks are either full documents or sections within documents.
    They are the unit of retrieval in semantic search.
    """

    document_id: str
    """ID of the parent document."""

    chunk_type: ChunkType
    """Whether this is a document or section chunk."""

    content: str
    """Text content of the chunk."""

    id: int | None = None
    """Database ID (auto-assigned)."""

    section_heading: str | None = None
    """Heading text if this is a section chunk."""

    embedding: npt.NDArray[np.float32] | None = None
    """Dense embedding vector (1024 dimensions for BGE-M3)."""

    sparse_embedding: dict[str, float] | None = None
    """Sparse embedding for reranking (term -> weight)."""

    token_count: int = 0
    """Token count for this chunk."""

    created_at: datetime | None = None
    """When the chunk was created."""

    @property
    def has_embedding(self) -> bool:
        """Check if the chunk has a dense embedding."""
        return self.embedding is not None

    @property
    def has_sparse_embedding(self) -> bool:
        """Check if the chunk has a sparse embedding."""
        return self.sparse_embedding is not None and len(self.sparse_embedding) > 0

    def to_dict(self) -> dict[str, Any]:
        """
        Convert chunk to dictionary for serialization.

        Note: Embeddings are converted to lists for JSON compatibility.

        Returns:
            Dictionary representation of the chunk
        """
        result: dict[str, Any] = {
            "document_id": self.document_id,
            "chunk_type": self.chunk_type.value,
            "content": self.content,
            "token_count": self.token_count,
        }

        if self.id is not None:
            result["id"] = self.id

        if self.section_heading:
            result["section_heading"] = self.section_heading

        if self.embedding is not None:
            result["embedding"] = self.embedding.tolist()

        if self.sparse_embedding:
            result["sparse_embedding"] = self.sparse_embedding

        if self.created_at:
            result["created_at"] = self.created_at.isoformat()

        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Chunk:
        """
        Create a Chunk from a dictionary.

        Args:
            data: Dictionary with chunk data

        Returns:
            Chunk instance
        """
        from datetime import datetime as dt

        embedding = None
        if "embedding" in data and data["embedding"] is not None:
            embedding = np.array(data["embedding"], dtype=np.float32)

        created_at = None
        if "created_at" in data and data["created_at"]:
            created_val = data["created_at"]
            if isinstance(created_val, str):
                created_at = dt.fromisoformat(created_val)

        return cls(
            id=data.get("id"),
            document_id=data["document_id"],
            chunk_type=ChunkType(data["chunk_type"]),
            content=data["content"],
            section_heading=data.get("section_heading"),
            embedding=embedding,
            sparse_embedding=data.get("sparse_embedding"),
            token_count=data.get("token_count", 0),
            created_at=created_at,
        )


@dataclass
class EmbeddingResult:
    """
    Result of embedding generation.

    Contains both dense and sparse embeddings from BGE-M3.
    """

    dense: npt.NDArray[np.float32]
    """Dense embeddings, shape (n, 1024)."""

    sparse: list[dict[str, float]] = field(default_factory=list)
    """Sparse embeddings, list of {term: weight} dicts."""

    @property
    def count(self) -> int:
        """Number of embeddings in this result."""
        return len(self.dense)

    def get_dense(self, index: int) -> npt.NDArray[np.float32]:
        """
        Get dense embedding at index.

        Args:
            index: Index of the embedding

        Returns:
            1D array of shape (1024,)
        """
        result: npt.NDArray[np.float32] = self.dense[index]
        return result

    def get_sparse(self, index: int) -> dict[str, float]:
        """
        Get sparse embedding at index.

        Args:
            index: Index of the embedding

        Returns:
            Dictionary of term -> weight
        """
        if index < len(self.sparse):
            return self.sparse[index]
        return {}
