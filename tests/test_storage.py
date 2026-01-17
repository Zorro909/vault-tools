"""Tests for the storage module."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from vault_tools.lib.exceptions import StorageError
from vault_tools.lib.storage import SCHEMA_VERSION, Storage, _sanitize_connection_string
from vault_tools.models.chunk import Chunk, ChunkType
from vault_tools.models.document import Document

if TYPE_CHECKING:
    pass


class TestStorageUnit:
    """Unit tests for Storage class (no real DB connection)."""

    def test_init(self) -> None:
        """Test Storage initialization."""
        storage = Storage("postgresql://localhost/test")
        assert storage._connection_string == "postgresql://localhost/test"
        assert storage._conn is None

    def test_is_available_no_connection(self) -> None:
        """Test is_available returns False when DB not reachable."""
        storage = Storage("postgresql://invalid:5432/nonexistent")
        assert storage.is_available() is False

    def test_connect_failure(self) -> None:
        """Test connect raises StorageError on failure."""
        storage = Storage("postgresql://invalid:5432/nonexistent")
        with pytest.raises(StorageError, match="Failed to connect"):
            storage.connect()


class TestStorageWithMock:
    """Tests using mocked database connection."""

    @pytest.fixture
    def mock_storage(self) -> Storage:
        """Create a Storage instance with mocked connection."""
        storage = Storage("postgresql://localhost/test")
        return storage

    def test_get_schema_version_not_initialized(self, mock_storage: Storage) -> None:
        """Test get_schema_version returns None when table doesn't exist."""
        with patch.object(mock_storage, "connect") as mock_connect:
            mock_conn = MagicMock()
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = None
            mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
            mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
            mock_connect.return_value = mock_conn

            # Should return None when no version found
            result = mock_storage.get_schema_version()
            assert result is None

    def test_close_when_not_connected(self, mock_storage: Storage) -> None:
        """Test close is safe when not connected."""
        mock_storage.close()  # Should not raise


class TestDocumentModel:
    """Tests for Document to storage conversion."""

    def test_document_to_storage_format(self) -> None:
        """Test that Document can be prepared for storage."""
        doc = Document(
            id="todos/test",
            path=Path("todos/test.md"),
            doc_type="todo",
            title="Test Todo",
            content="Test content",
            raw_content="---\nstatus: offen\n---\n\nTest content",
            frontmatter={"status": "offen"},
            links=["other/doc"],
            token_count=10,
            file_mtime=datetime(2026, 1, 17, 12, 0, 0),
        )

        # Check all fields are accessible
        assert doc.id == "todos/test"
        assert str(doc.path) == "todos/test.md"
        assert doc.doc_type == "todo"
        assert doc.title == "Test Todo"
        assert doc.content == "Test content"
        assert doc.frontmatter == {"status": "offen"}
        assert doc.links == ["other/doc"]
        assert doc.token_count == 10


class TestChunkModel:
    """Tests for Chunk to storage conversion."""

    def test_chunk_with_embedding(self) -> None:
        """Test Chunk with embedding data."""
        embedding = np.random.rand(1024).astype(np.float32)
        sparse = {"test": 0.5, "word": 0.3}

        chunk = Chunk(
            id=None,  # New chunk, no ID yet
            document_id="todos/test",
            chunk_type=ChunkType.DOCUMENT,
            section_heading=None,
            content="Test content for embedding",
            embedding=embedding,
            sparse_embedding=sparse,
            token_count=5,
        )

        assert chunk.document_id == "todos/test"
        assert chunk.chunk_type == ChunkType.DOCUMENT
        assert chunk.has_embedding is True
        assert chunk.has_sparse_embedding is True
        assert chunk.embedding is not None
        assert chunk.embedding.shape == (1024,)

    def test_chunk_without_embedding(self) -> None:
        """Test Chunk without embedding (before embedding generation)."""
        chunk = Chunk(
            id=None,
            document_id="todos/test",
            chunk_type=ChunkType.SECTION,
            section_heading="## Header",
            content="Section content",
            embedding=None,
            sparse_embedding=None,
            token_count=3,
        )

        assert chunk.has_embedding is False
        assert chunk.has_sparse_embedding is False

    def test_chunk_to_dict(self) -> None:
        """Test chunk serialization to dict."""
        embedding = np.array([0.1, 0.2, 0.3], dtype=np.float32)
        chunk = Chunk(
            id=1,
            document_id="test/doc",
            chunk_type=ChunkType.DOCUMENT,
            section_heading=None,
            content="content",
            embedding=embedding,
            sparse_embedding={"word": 0.5},
            token_count=1,
        )

        data = chunk.to_dict()

        assert data["id"] == 1
        assert data["document_id"] == "test/doc"
        assert data["chunk_type"] == "document"
        assert data["content"] == "content"
        # Compare with approximate equality for floats
        assert len(data["embedding"]) == 3
        assert abs(data["embedding"][0] - 0.1) < 0.001
        assert abs(data["embedding"][1] - 0.2) < 0.001
        assert abs(data["embedding"][2] - 0.3) < 0.001
        assert data["sparse_embedding"] == {"word": 0.5}


class TestSchemaVersion:
    """Tests for schema versioning."""

    def test_schema_version_constant(self) -> None:
        """Test that SCHEMA_VERSION is defined."""
        assert SCHEMA_VERSION == 1


class TestStorageStats:
    """Tests for storage statistics (with mocked data)."""

    def test_stats_structure(self) -> None:
        """Test that get_stats returns expected structure."""
        storage = Storage("postgresql://localhost/test")

        with patch.object(storage, "connect") as mock_connect:
            mock_conn = MagicMock()
            mock_cursor = MagicMock()

            # Mock fetchone/fetchall responses
            mock_cursor.fetchone.side_effect = [
                {"count": 10},  # doc count
                {"count": 25},  # chunk count
                {"count": 20},  # embedded count
                {"max": 1},  # schema version
            ]
            mock_cursor.fetchall.return_value = [
                {"doc_type": "todo", "count": 5},
                {"doc_type": "ereignis", "count": 3},
                {"doc_type": "geschehnis", "count": 2},
            ]

            mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
            mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
            mock_connect.return_value = mock_conn

            # Mock get_schema_version
            with patch.object(storage, "get_schema_version", return_value=1):
                stats = storage.get_stats()

            assert "documents" in stats
            assert "documents_by_type" in stats
            assert "chunks" in stats
            assert "chunks_with_embeddings" in stats
            assert "schema_version" in stats


class TestSanitizeConnectionString:
    """Tests for connection string sanitization."""

    def test_sanitize_with_password(self) -> None:
        """Test that password is masked in connection string."""
        conn_str = "postgresql://user:secret_password@localhost:5432/dbname"
        result = _sanitize_connection_string(conn_str)
        assert "secret_password" not in result
        assert "***" in result
        assert "localhost" in result
        assert "user" in result

    def test_sanitize_preserves_host_and_db(self) -> None:
        """Test that host and database are preserved."""
        conn_str = "postgresql://myuser:mypass@myhost.com:5432/mydb"
        result = _sanitize_connection_string(conn_str)
        assert result == "postgresql://myuser:***@myhost.com:5432/mydb"

    def test_sanitize_non_standard_format(self) -> None:
        """Test sanitization of non-standard connection strings."""
        conn_str = "host=localhost dbname=test user=admin password=secret"
        result = _sanitize_connection_string(conn_str)
        # Should truncate since it doesn't match URL pattern
        assert len(result) <= 33  # 30 chars + "..."
        assert "secret" not in result
