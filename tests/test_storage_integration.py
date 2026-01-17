"""Integration tests for storage module with real database.

These tests require a PostgreSQL database with pgvector extension.
Set DATABASE_URL environment variable to run these tests.

Run with: pytest tests/test_storage_integration.py -v
Skip with: pytest tests/ --ignore=tests/test_storage_integration.py
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from vault_tools.lib.storage import Storage
from vault_tools.models.chunk import Chunk, ChunkType
from vault_tools.models.document import Document

if TYPE_CHECKING:
    pass


# Skip all tests if no database URL is set
DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(
    DATABASE_URL is None,
    reason="DATABASE_URL environment variable not set",
)


@pytest.fixture
def storage() -> Storage:
    """Create a storage instance connected to test database."""
    assert DATABASE_URL is not None
    return Storage(DATABASE_URL)


@pytest.fixture
def connected_storage(storage: Storage) -> Storage:
    """Create a connected storage instance."""
    storage.connect()
    yield storage
    storage.close()


@pytest.fixture
def initialized_storage(connected_storage: Storage) -> Storage:
    """Create a storage with initialized schema."""
    connected_storage.init_schema()
    return connected_storage


@pytest.fixture
def sample_document() -> Document:
    """Create a sample document for testing."""
    return Document(
        id="test/integration-doc",
        path=Path("test/integration-doc.md"),
        doc_type="todo",
        title="Integration Test Todo",
        content="This is a test document for integration testing.",
        raw_content="---\nstatus: offen\n---\n\nThis is a test document for integration testing.",
        frontmatter={"status": "offen"},
        links=[],
        token_count=15,
        file_mtime=datetime.now(),
    )


@pytest.fixture
def sample_chunk(sample_document: Document) -> Chunk:
    """Create a sample chunk with embedding for testing."""
    embedding = np.random.rand(1024).astype(np.float32)
    embedding = embedding / np.linalg.norm(embedding)  # Normalize

    return Chunk(
        id=None,
        document_id=sample_document.id,
        chunk_type=ChunkType.DOCUMENT,
        section_heading=None,
        content=sample_document.content,
        embedding=embedding,
        sparse_embedding={"test": 0.5, "integration": 0.3, "document": 0.2},
        token_count=15,
    )


class TestStorageConnection:
    """Tests for database connection."""

    def test_connect_success(self, storage: Storage) -> None:
        """Test successful database connection."""
        conn = storage.connect()
        assert conn is not None
        assert not conn.closed
        storage.close()

    def test_is_available(self, storage: Storage) -> None:
        """Test is_available returns True for valid database."""
        assert storage.is_available() is True

    def test_close_connection(self, connected_storage: Storage) -> None:
        """Test closing database connection."""
        assert connected_storage._conn is not None
        connected_storage.close()
        assert connected_storage._conn is None


class TestSchemaManagement:
    """Tests for schema initialization and versioning."""

    def test_init_schema(self, connected_storage: Storage) -> None:
        """Test schema initialization creates tables."""
        connected_storage.init_schema()
        version = connected_storage.get_schema_version()
        assert version == 1

    def test_schema_version(self, initialized_storage: Storage) -> None:
        """Test getting schema version."""
        version = initialized_storage.get_schema_version()
        assert version is not None
        assert version >= 1


class TestDocumentOperations:
    """Tests for document CRUD operations."""

    def test_upsert_document(self, initialized_storage: Storage, sample_document: Document) -> None:
        """Test inserting a document."""
        initialized_storage.upsert_document(sample_document)

        # Retrieve and verify
        doc = initialized_storage.get_document(sample_document.id)
        assert doc is not None
        assert doc["id"] == sample_document.id
        assert doc["title"] == sample_document.title
        assert doc["doc_type"] == "todo"

        # Cleanup
        initialized_storage.delete_document(sample_document.id)

    def test_update_document(self, initialized_storage: Storage, sample_document: Document) -> None:
        """Test updating an existing document."""
        # Insert
        initialized_storage.upsert_document(sample_document)

        # Update title
        sample_document.title = "Updated Title"
        initialized_storage.upsert_document(sample_document)

        # Verify update
        doc = initialized_storage.get_document(sample_document.id)
        assert doc is not None
        assert doc["title"] == "Updated Title"

        # Cleanup
        initialized_storage.delete_document(sample_document.id)

    def test_delete_document(self, initialized_storage: Storage, sample_document: Document) -> None:
        """Test deleting a document."""
        initialized_storage.upsert_document(sample_document)
        deleted = initialized_storage.delete_document(sample_document.id)
        assert deleted is True

        # Verify deletion
        doc = initialized_storage.get_document(sample_document.id)
        assert doc is None

    def test_delete_nonexistent_document(self, initialized_storage: Storage) -> None:
        """Test deleting a document that doesn't exist."""
        deleted = initialized_storage.delete_document("nonexistent/doc")
        assert deleted is False

    def test_get_document_by_path(
        self, initialized_storage: Storage, sample_document: Document
    ) -> None:
        """Test getting a document by path."""
        initialized_storage.upsert_document(sample_document)

        doc = initialized_storage.get_document_by_path(sample_document.path)
        assert doc is not None
        assert doc["id"] == sample_document.id

        # Cleanup
        initialized_storage.delete_document(sample_document.id)


class TestChunkOperations:
    """Tests for chunk CRUD operations."""

    def test_upsert_chunk(
        self,
        initialized_storage: Storage,
        sample_document: Document,
        sample_chunk: Chunk,
    ) -> None:
        """Test inserting a chunk."""
        # Insert document first (FK constraint)
        initialized_storage.upsert_document(sample_document)

        # Insert chunk
        initialized_storage.upsert_chunks([sample_chunk])

        # Verify
        chunks = initialized_storage.get_chunks_for_document(sample_document.id)
        assert len(chunks) == 1
        assert chunks[0]["content"] == sample_chunk.content

        # Cleanup
        initialized_storage.delete_document(sample_document.id)

    def test_atomic_upsert(
        self,
        initialized_storage: Storage,
        sample_document: Document,
        sample_chunk: Chunk,
    ) -> None:
        """Test atomic document + chunks upsert."""
        initialized_storage.upsert_document_atomic(sample_document, [sample_chunk])

        # Verify document
        doc = initialized_storage.get_document(sample_document.id)
        assert doc is not None

        # Verify chunk
        chunks = initialized_storage.get_chunks_for_document(sample_document.id)
        assert len(chunks) == 1

        # Cleanup
        initialized_storage.delete_document(sample_document.id)

    def test_cascade_delete(
        self,
        initialized_storage: Storage,
        sample_document: Document,
        sample_chunk: Chunk,
    ) -> None:
        """Test that deleting document deletes chunks."""
        initialized_storage.upsert_document_atomic(sample_document, [sample_chunk])

        # Delete document
        initialized_storage.delete_document(sample_document.id)

        # Verify chunks are also deleted
        chunks = initialized_storage.get_chunks_for_document(sample_document.id)
        assert len(chunks) == 0


class TestVectorSearch:
    """Tests for vector similarity search."""

    def test_search_similar(
        self,
        initialized_storage: Storage,
        sample_document: Document,
        sample_chunk: Chunk,
    ) -> None:
        """Test vector similarity search."""
        initialized_storage.upsert_document_atomic(sample_document, [sample_chunk])

        # Search with the same embedding (should find itself)
        assert sample_chunk.embedding is not None
        results = initialized_storage.search_similar(sample_chunk.embedding, limit=5)

        assert len(results) >= 1
        # First result should be the document itself (highest similarity)
        assert results[0]["document_id"] == sample_document.id
        assert results[0]["similarity"] > 0.99  # Should be very similar to itself

        # Cleanup
        initialized_storage.delete_document(sample_document.id)

    def test_search_with_type_filter(
        self,
        initialized_storage: Storage,
        sample_document: Document,
        sample_chunk: Chunk,
    ) -> None:
        """Test vector search with document type filter."""
        initialized_storage.upsert_document_atomic(sample_document, [sample_chunk])

        assert sample_chunk.embedding is not None

        # Search with correct type filter
        results = initialized_storage.search_similar(
            sample_chunk.embedding, limit=5, doc_type="todo"
        )
        assert len(results) >= 1

        # Search with wrong type filter
        results_wrong_type = initialized_storage.search_similar(
            sample_chunk.embedding, limit=5, doc_type="ereignis"
        )
        assert len(results_wrong_type) == 0

        # Cleanup
        initialized_storage.delete_document(sample_document.id)


class TestStorageStats:
    """Tests for storage statistics."""

    def test_get_stats(
        self,
        initialized_storage: Storage,
        sample_document: Document,
        sample_chunk: Chunk,
    ) -> None:
        """Test getting storage statistics."""
        # Insert test data
        initialized_storage.upsert_document_atomic(sample_document, [sample_chunk])

        stats = initialized_storage.get_stats()

        assert "documents" in stats
        assert "chunks" in stats
        assert "chunks_with_embeddings" in stats
        assert "documents_by_type" in stats
        assert "schema_version" in stats

        assert stats["documents"] >= 1
        assert stats["chunks"] >= 1
        assert stats["chunks_with_embeddings"] >= 1

        # Cleanup
        initialized_storage.delete_document(sample_document.id)


class TestTransactions:
    """Tests for transaction handling."""

    def test_transaction_commit(
        self, initialized_storage: Storage, sample_document: Document
    ) -> None:
        """Test transaction commits on success."""
        with initialized_storage.transaction():
            initialized_storage._upsert_document_internal(
                initialized_storage._conn,
                sample_document,  # type: ignore[arg-type]
            )

        # Verify document was committed
        doc = initialized_storage.get_document(sample_document.id)
        assert doc is not None

        # Cleanup
        initialized_storage.delete_document(sample_document.id)

    def test_transaction_rollback(self, initialized_storage: Storage) -> None:
        """Test transaction rollback on error."""
        doc = Document(
            id="test/rollback-doc",
            path=Path("test/rollback-doc.md"),
            doc_type="todo",
            title="Rollback Test",
            content="This should be rolled back.",
            raw_content="---\nstatus: offen\n---\n\nThis should be rolled back.",
            frontmatter={"status": "offen"},
            links=[],
            token_count=5,
            file_mtime=datetime.now(),
        )

        try:
            with initialized_storage.transaction() as conn:
                initialized_storage._upsert_document_internal(conn, doc)
                # Force an error
                raise ValueError("Intentional error for rollback test")
        except Exception:
            pass

        # Verify document was NOT committed
        result = initialized_storage.get_document(doc.id)
        assert result is None
