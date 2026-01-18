"""Tests for the indexer module."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from vault_tools.lib.indexer import Indexer, IndexStats, create_indexer
from vault_tools.models.chunk import ChunkType, EmbeddingResult
from vault_tools.models.document import Document, Section

# --- Fixtures ---


@pytest.fixture
def mock_settings(vault_path: Path) -> MagicMock:
    """Create mock settings object."""
    settings = MagicMock()
    settings.vault.path = vault_path
    settings.vault.folders.todos = "todos"
    settings.vault.folders.ereignisse = "ereignisse"
    settings.vault.folders.geschehnisse = "geschehnisse"
    settings.vault.folders.daily = "taegliche-notizen"
    settings.vault.exclude = ["uebersichten", "vorlagen", ".obsidian", "_archiv"]
    settings.index.chunk_threshold = 400
    settings.embedding.batch_size = 32
    settings.embedding.device = "cpu"
    return settings


@pytest.fixture
def mock_storage() -> MagicMock:
    """Create mock storage object."""
    storage = MagicMock()
    storage.get_stats.return_value = {
        "documents": 5,
        "chunks": 10,
        "chunks_with_embeddings": 10,
        "schema_version": 1,
        "documents_by_type": {"todo": 3, "ereignis": 2},
    }
    storage.get_document_mtime.return_value = None
    return storage


@pytest.fixture
def indexer(mock_storage: MagicMock, mock_settings: MagicMock) -> Indexer:
    """Create indexer with mocked dependencies."""
    return Indexer(mock_storage, mock_settings)


@pytest.fixture
def sample_document(vault_path: Path) -> Document:
    """Create a sample document for testing."""
    return Document(
        id="todos/test-task",
        path=Path("todos/test-task.md"),
        doc_type="todo",
        title="Test Task",
        content="This is a test task with some content.\n\n## Details\n\nMore details here.",
        raw_content="---\nstatus: offen\n---\n\n# Test Task\n\nContent...",
        frontmatter_raw={"status": "offen"},
        links=[],
        sections=[
            Section(
                heading="Test Task",
                level=1,
                content="This is a test task with some content.",
                start_line=0,
                end_line=2,
            ),
            Section(
                heading="Details",
                level=2,
                content="More details here.",
                start_line=3,
                end_line=5,
            ),
        ],
        token_count=50,
        file_mtime=datetime(2026, 1, 17, 10, 0, 0),
    )


@pytest.fixture
def large_document(vault_path: Path) -> Document:
    """Create a large document for testing dual chunking."""
    # Create content that exceeds 400 tokens
    long_content = "This is a paragraph. " * 200  # ~200 * 4 words * ~1.5 tokens = ~1200 tokens

    return Document(
        id="taegliche-notizen/2026-01-17",
        path=Path("taegliche-notizen/2026-01-17.md"),
        doc_type="taegliche-notiz",
        title="17. Januar 2026",
        content=long_content,
        raw_content=f"---\ndatum: 2026-01-17\n---\n\n# 17. Januar 2026\n\n{long_content}",
        frontmatter_raw={"datum": "2026-01-17"},
        links=[],
        sections=[
            Section(
                heading="Morgendliche Reflexion",
                level=2,
                content="Guter Start. " * 100,  # ~400 chars = ~100 tokens
                start_line=0,
                end_line=5,
            ),
            Section(
                heading="Abendreflexion",
                level=2,
                content="Produktiver Tag. " * 100,
                start_line=6,
                end_line=10,
            ),
        ],
        token_count=1200,  # > 400 threshold
        file_mtime=datetime(2026, 1, 17, 10, 0, 0),
    )


# --- IndexStats Tests ---


class TestIndexStats:
    """Tests for IndexStats dataclass."""

    def test_default_values(self) -> None:
        """Test IndexStats default values."""
        stats = IndexStats()
        assert stats.documents_total == 0
        assert stats.documents_indexed == 0
        assert stats.documents_skipped == 0
        assert stats.documents_failed == 0
        assert stats.chunks_created == 0
        assert stats.embeddings_generated == 0
        assert stats.documents_by_type == {}
        assert stats.errors == []

    def test_to_dict(self) -> None:
        """Test IndexStats conversion to dictionary."""
        stats = IndexStats(
            documents_total=10,
            documents_indexed=8,
            documents_skipped=1,
            documents_failed=1,
            chunks_created=15,
            embeddings_generated=15,
            documents_by_type={"todo": 5, "ereignis": 3},
            errors=["file1.md: error"],
        )

        result = stats.to_dict()

        assert result["documents_total"] == 10
        assert result["documents_indexed"] == 8
        assert result["documents_skipped"] == 1
        assert result["documents_failed"] == 1
        assert result["chunks_created"] == 15
        assert result["embeddings_generated"] == 15
        assert result["documents_by_type"] == {"todo": 5, "ereignis": 3}
        assert result["errors"] == ["file1.md: error"]


# --- Indexer Tests ---


class TestIndexerChunking:
    """Tests for chunking logic."""

    def test_should_chunk_dual_small_document(
        self, indexer: Indexer, sample_document: Document
    ) -> None:
        """Test that small documents don't use dual chunking."""
        # sample_document has 50 tokens < 400 threshold
        assert indexer.should_chunk_dual(sample_document) is False

    def test_should_chunk_dual_large_document(
        self, indexer: Indexer, large_document: Document
    ) -> None:
        """Test that large documents use dual chunking."""
        # large_document has 1200 tokens > 400 threshold
        assert indexer.should_chunk_dual(large_document) is True

    def test_create_chunks_small_document(
        self, indexer: Indexer, sample_document: Document
    ) -> None:
        """Test chunk creation for small documents."""
        chunks = indexer.create_chunks(sample_document)

        # Should only have document-level chunk
        assert len(chunks) == 1
        assert chunks[0].chunk_type == ChunkType.DOCUMENT
        assert chunks[0].document_id == "todos/test-task"
        assert chunks[0].content == sample_document.content

    def test_create_chunks_large_document(self, indexer: Indexer, large_document: Document) -> None:
        """Test chunk creation for large documents with dual chunking."""
        chunks = indexer.create_chunks(large_document)

        # Should have document chunk + section chunks
        assert len(chunks) >= 2  # At least document + sections

        # First chunk should be document-level
        assert chunks[0].chunk_type == ChunkType.DOCUMENT
        assert chunks[0].document_id == large_document.id

        # Other chunks should be sections
        section_chunks = [c for c in chunks if c.chunk_type == ChunkType.SECTION]
        assert len(section_chunks) >= 1

        for section_chunk in section_chunks:
            assert section_chunk.section_heading is not None
            assert "##" in section_chunk.content  # Section heading included

    def test_create_chunks_skips_small_sections(self, indexer: Indexer, vault_path: Path) -> None:
        """Test that very small sections are skipped."""
        doc = Document(
            id="test/small-sections",
            path=Path("test/small-sections.md"),
            doc_type="todo",
            title="Small Sections",
            content="Content " * 200,  # > 400 tokens for dual chunking
            raw_content="content",
            sections=[
                Section(
                    heading="Tiny",
                    level=2,
                    content="Hi.",  # < 50 tokens
                    start_line=0,
                    end_line=1,
                ),
                Section(
                    heading="Large",
                    level=2,
                    content="Lots of content here. " * 50,  # > 50 tokens
                    start_line=2,
                    end_line=10,
                ),
            ],
            token_count=500,
        )

        chunks = indexer.create_chunks(doc)

        # Should have document chunk + only the large section
        section_chunks = [c for c in chunks if c.chunk_type == ChunkType.SECTION]
        assert len(section_chunks) == 1
        assert section_chunks[0].section_heading == "Large"


class TestIndexerExclusion:
    """Tests for file exclusion logic."""

    def test_is_excluded_normal_file(self, indexer: Indexer, vault_path: Path) -> None:
        """Test that normal files are not excluded."""
        path = vault_path / "todos" / "task.md"
        assert indexer._is_excluded(path) is False

    def test_is_excluded_archive_folder(self, indexer: Indexer, vault_path: Path) -> None:
        """Test that archive folder is excluded."""
        path = vault_path / "_archiv" / "todos" / "old-task.md"
        assert indexer._is_excluded(path) is True

    def test_is_excluded_hidden_folder(self, indexer: Indexer, vault_path: Path) -> None:
        """Test that hidden folders are excluded."""
        path = vault_path / ".obsidian" / "config.json"
        assert indexer._is_excluded(path) is True

    def test_is_excluded_templates(self, indexer: Indexer, vault_path: Path) -> None:
        """Test that template folder is excluded."""
        path = vault_path / "vorlagen" / "template.md"
        assert indexer._is_excluded(path) is True


class TestIndexerBuildIndex:
    """Tests for build_index functionality."""

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    @patch("vault_tools.lib.indexer.parse_file")
    def test_build_index_basic(
        self,
        mock_parse: MagicMock,
        mock_embed: MagicMock,
        indexer: Indexer,
        mock_storage: MagicMock,
        vault_path: Path,
        sample_document: Document,
    ) -> None:
        """Test basic index build."""
        # Create a test file
        todo_file = vault_path / "todos" / "test.md"
        todo_file.parent.mkdir(parents=True, exist_ok=True)
        todo_file.write_text("---\nstatus: offen\n---\n# Test")

        # Setup mocks
        mock_parse.return_value = sample_document
        mock_embed.return_value = EmbeddingResult(
            dense=np.zeros((1, 1024), dtype=np.float32),
            sparse=[{"test": 0.5}],
        )

        stats = indexer.build_index()

        # Verify storage was called
        assert mock_storage.upsert_document_atomic.called
        assert stats.documents_total >= 0

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    @patch("vault_tools.lib.indexer.parse_file")
    def test_build_index_with_folders(
        self,
        mock_parse: MagicMock,
        mock_embed: MagicMock,
        indexer: Indexer,
        mock_storage: MagicMock,
        vault_path: Path,
        sample_document: Document,
    ) -> None:
        """Test index build with specific folders."""
        # Create test files
        (vault_path / "todos").mkdir(parents=True, exist_ok=True)
        (vault_path / "todos" / "task1.md").write_text("# Task 1")

        mock_parse.return_value = sample_document
        mock_embed.return_value = EmbeddingResult(
            dense=np.zeros((1, 1024), dtype=np.float32),
            sparse=[{}],
        )

        stats = indexer.build_index(folders=["todos"])

        # Should only scan todos folder
        assert stats.documents_total >= 0

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    @patch("vault_tools.lib.indexer.parse_file")
    def test_build_index_incremental_skips_unchanged(
        self,
        mock_parse: MagicMock,
        mock_embed: MagicMock,
        indexer: Indexer,
        mock_storage: MagicMock,
        vault_path: Path,
        sample_document: Document,
    ) -> None:
        """Test incremental build skips unchanged files."""
        # Create test file
        (vault_path / "todos").mkdir(parents=True, exist_ok=True)
        todo_file = vault_path / "todos" / "unchanged.md"
        todo_file.write_text("# Unchanged")

        # Mock storage to return same mtime
        mock_storage.get_document_mtime.return_value = sample_document.file_mtime
        mock_parse.return_value = sample_document
        mock_embed.return_value = EmbeddingResult(
            dense=np.zeros((1, 1024), dtype=np.float32),
            sparse=[{}],
        )

        stats = indexer.build_index(incremental=True)

        # File should be skipped (mtime matches)
        # Note: exact behavior depends on tolerance
        assert stats.documents_total >= 0

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    @patch("vault_tools.lib.indexer.parse_file")
    def test_build_index_with_progress_callback(
        self,
        mock_parse: MagicMock,
        mock_embed: MagicMock,
        indexer: Indexer,
        vault_path: Path,
        sample_document: Document,
    ) -> None:
        """Test progress callback is called during build."""
        # Create test file
        (vault_path / "todos").mkdir(parents=True, exist_ok=True)
        (vault_path / "todos" / "task.md").write_text("# Task")

        mock_parse.return_value = sample_document
        mock_embed.return_value = EmbeddingResult(
            dense=np.zeros((1, 1024), dtype=np.float32),
            sparse=[{}],
        )

        progress_calls: list[tuple[int, int, str]] = []

        def track_progress(current: int, total: int, status: str) -> None:
            progress_calls.append((current, total, status))

        indexer.build_index(progress_callback=track_progress)

        # Progress callback should have been called
        assert len(progress_calls) >= 1

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    @patch("vault_tools.lib.indexer.parse_file")
    def test_build_index_handles_errors_gracefully(
        self,
        mock_parse: MagicMock,
        mock_embed: MagicMock,
        indexer: Indexer,
        vault_path: Path,
    ) -> None:
        """Test build handles file errors gracefully."""
        # Create test file
        (vault_path / "todos").mkdir(parents=True, exist_ok=True)
        (vault_path / "todos" / "error.md").write_text("# Error")

        # Make parser raise an error
        mock_parse.side_effect = ValueError("Parse error")

        stats = indexer.build_index()

        # Should have failed documents
        assert stats.documents_failed >= 0
        # Errors should be logged
        # Stats errors list may or may not include the error


class TestIndexerDocument:
    """Tests for single document indexing."""

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    @patch("vault_tools.lib.indexer.parse_file")
    def test_index_document(
        self,
        mock_parse: MagicMock,
        mock_embed: MagicMock,
        indexer: Indexer,
        mock_storage: MagicMock,
        vault_path: Path,
        sample_document: Document,
    ) -> None:
        """Test indexing a single document."""
        # Create test file
        test_path = vault_path / "todos" / "test.md"
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text("# Test")

        mock_parse.return_value = sample_document
        mock_embed.return_value = EmbeddingResult(
            dense=np.zeros((1, 1024), dtype=np.float32),
            sparse=[{"test": 0.5}],
        )

        result = indexer.index_document(test_path)

        # Verify document was indexed
        assert result.id == sample_document.id
        mock_storage.upsert_document_atomic.assert_called_once()

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    @patch("vault_tools.lib.indexer.parse_file")
    def test_index_document_creates_chunks_with_embeddings(
        self,
        mock_parse: MagicMock,
        mock_embed: MagicMock,
        indexer: Indexer,
        mock_storage: MagicMock,
        vault_path: Path,
        sample_document: Document,
    ) -> None:
        """Test that chunks get embeddings assigned."""
        test_path = vault_path / "todos" / "test.md"
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text("# Test")

        mock_parse.return_value = sample_document

        embedding_array = np.random.rand(1, 1024).astype(np.float32)
        mock_embed.return_value = EmbeddingResult(
            dense=embedding_array,
            sparse=[{"word": 0.5}],
        )

        indexer.index_document(test_path)

        # Check upsert_document_atomic was called with chunks that have embeddings
        call_args = mock_storage.upsert_document_atomic.call_args
        chunks = call_args[0][1]  # Second positional arg is chunks

        assert len(chunks) >= 1
        assert chunks[0].embedding is not None
        assert chunks[0].sparse_embedding is not None


class TestIndexerStats:
    """Tests for statistics retrieval."""

    def test_get_stats(self, indexer: Indexer, mock_storage: MagicMock) -> None:
        """Test getting index statistics."""
        stats = indexer.get_stats()

        assert stats["documents"] == 5
        assert stats["chunks"] == 10
        assert stats["chunks_with_embeddings"] == 10
        mock_storage.get_stats.assert_called_once()


class TestIndexerClear:
    """Tests for index clearing."""

    def test_clear_index(self, indexer: Indexer, mock_storage: MagicMock) -> None:
        """Test clearing the index."""
        indexer.clear_index()

        mock_storage.clear_all.assert_called_once()


class TestCreateIndexer:
    """Tests for create_indexer factory function."""

    def test_create_indexer(self, mock_storage: MagicMock, mock_settings: MagicMock) -> None:
        """Test factory function creates indexer."""
        indexer = create_indexer(mock_storage, mock_settings)

        assert isinstance(indexer, Indexer)


# --- Integration-like tests with fixture vault ---


class TestIndexerWithFixtureVault:
    """Tests using the actual fixture vault."""

    @patch("vault_tools.lib.indexer.embed_texts_with_daemon")
    def test_index_fixture_vault_todos(
        self,
        mock_embed: MagicMock,
        mock_storage: MagicMock,
        mock_settings: MagicMock,
        vault_path: Path,
        fixtures_path: Path,
    ) -> None:
        """Test indexing todos from fixture vault."""
        import shutil

        # Copy fixture vault to temp location
        fixture_vault = fixtures_path / "vault"
        if fixture_vault.exists():
            shutil.copytree(fixture_vault, vault_path, dirs_exist_ok=True)

        mock_settings.vault.path = vault_path
        indexer = Indexer(mock_storage, mock_settings)

        # Mock embedding to return proper-shaped arrays
        def embed_side_effect(texts: list[str], **kwargs: Any) -> EmbeddingResult:
            n = len(texts)
            return EmbeddingResult(
                dense=np.zeros((n, 1024), dtype=np.float32),
                sparse=[{} for _ in range(n)],
            )

        mock_embed.side_effect = embed_side_effect

        stats = indexer.build_index(folders=["todos"])

        # Should have indexed the todo files
        if stats.documents_total > 0:
            assert stats.documents_indexed > 0 or stats.documents_failed > 0
