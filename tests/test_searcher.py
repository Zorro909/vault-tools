"""Tests for the searcher module."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from vault_tools.lib.exceptions import SearchError
from vault_tools.lib.searcher import (
    PRIORITY_ORDER,
    Searcher,
    SearchFilters,
    SearchResult,
    create_searcher,
)
from vault_tools.models.frontmatter import TodoPrioritaet, TodoStatus

if TYPE_CHECKING:
    import numpy.typing as npt


# --- Fixtures ---


@pytest.fixture
def mock_storage() -> MagicMock:
    """Create a mock storage instance."""
    storage = MagicMock()
    storage.get_schema_version.return_value = 1
    return storage


@pytest.fixture
def searcher(mock_storage: MagicMock) -> Searcher:
    """Create a Searcher instance with mock storage."""
    return Searcher(mock_storage)


@pytest.fixture
def sample_embedding() -> npt.NDArray[np.float32]:
    """Create a sample embedding vector."""
    rng = np.random.default_rng(42)
    embedding = rng.random(1024).astype(np.float32)
    # Normalize
    embedding /= np.linalg.norm(embedding)
    return embedding


@pytest.fixture
def mock_embedding_result(sample_embedding: npt.NDArray[np.float32]) -> MagicMock:
    """Create a mock EmbeddingResult."""
    result = MagicMock()
    result.dense = sample_embedding.reshape(1, -1)
    result.sparse = [{"test": 0.5, "query": 0.3}]
    return result


# --- SearchFilters Tests ---


class TestSearchFilters:
    """Tests for SearchFilters dataclass."""

    def test_default_filters(self) -> None:
        """Test default filter values."""
        filters = SearchFilters()

        assert filters.doc_type is None
        assert filters.status is None
        assert filters.priority is None
        assert filters.priority_min is None
        assert filters.priority_max is None
        assert filters.date_exact is None
        assert filters.date_from is None
        assert filters.date_to is None
        assert filters.include_archived is False

    def test_has_filters_empty(self) -> None:
        """Test has_filters returns False for default filters."""
        filters = SearchFilters()
        assert filters.has_filters() is False

    def test_has_filters_with_doc_type(self) -> None:
        """Test has_filters returns True when doc_type is set."""
        filters = SearchFilters(doc_type="todo")
        assert filters.has_filters() is True

    def test_has_filters_with_status(self) -> None:
        """Test has_filters returns True when status is set."""
        filters = SearchFilters(status=TodoStatus.OFFEN)
        assert filters.has_filters() is True

    def test_has_filters_with_date(self) -> None:
        """Test has_filters returns True when date filter is set."""
        filters = SearchFilters(date_from=date(2026, 1, 1))
        assert filters.has_filters() is True

    def test_has_filters_include_archived_alone(self) -> None:
        """Test include_archived alone doesn't count as filter."""
        filters = SearchFilters(include_archived=True)
        assert filters.has_filters() is False


# --- SearchResult Tests ---


class TestSearchResult:
    """Tests for SearchResult dataclass."""

    def test_basic_result(self) -> None:
        """Test creating a basic SearchResult."""
        result = SearchResult(
            document_id="doc1",
            path="todos/test.md",
            title="Test Todo",
            doc_type="todo",
            content="Test content",
            score=0.85,
            chunk_type="document",
        )

        assert result.document_id == "doc1"
        assert result.path == "todos/test.md"
        assert result.title == "Test Todo"
        assert result.doc_type == "todo"
        assert result.score == 0.85
        assert result.chunk_type == "document"
        assert result.section_heading is None
        assert result.frontmatter == {}

    def test_result_with_section(self) -> None:
        """Test SearchResult with section heading."""
        result = SearchResult(
            document_id="doc1",
            path="docs/guide.md",
            title="Guide",
            doc_type="geschehnis",
            content="Section content",
            score=0.75,
            chunk_type="section",
            section_heading="Introduction",
        )

        assert result.section_heading == "Introduction"
        assert result.chunk_type == "section"

    def test_to_dict(self) -> None:
        """Test converting SearchResult to dictionary."""
        result = SearchResult(
            document_id="doc1",
            path="todos/test.md",
            title="Test",
            doc_type="todo",
            content="Content",
            score=0.8567,
            chunk_type="document",
            frontmatter={"status": "offen"},
            dense_score=0.85,
            sparse_score=0.4,
        )

        d = result.to_dict()

        assert d["document_id"] == "doc1"
        assert d["score"] == 0.8567  # Rounded to 4 decimal places
        assert d["content"] == "Content"  # Included by default
        assert d["frontmatter"] == {"status": "offen"}
        assert d["dense_score"] == 0.85
        assert d["sparse_score"] == 0.4

    def test_to_dict_without_content(self) -> None:
        """Test converting SearchResult to dictionary without content."""
        result = SearchResult(
            document_id="doc1",
            path="todos/test.md",
            title="Test",
            doc_type="todo",
            content="Content",
            score=0.85,
            chunk_type="document",
        )

        d = result.to_dict(include_content=False)

        assert d["document_id"] == "doc1"
        assert "content" not in d

    def test_to_dict_with_line_numbers(self) -> None:
        """Test converting SearchResult with line numbers."""
        result = SearchResult(
            document_id="doc1",
            path="docs/guide.md",
            title="Guide",
            doc_type="geschehnis",
            content="Section content",
            score=0.75,
            chunk_type="section",
            section_heading="Introduction",
            start_line=10,
            end_line=25,
        )

        d = result.to_dict(include_content=False)

        assert d["section_heading"] == "Introduction"
        assert d["start_line"] == 10
        assert d["end_line"] == 25
        assert "content" not in d


# --- Searcher Tests ---


class TestSearcher:
    """Tests for Searcher class."""

    def test_init(self, mock_storage: MagicMock) -> None:
        """Test Searcher initialization."""
        searcher = Searcher(mock_storage, dense_weight=0.8, sparse_weight=0.2)

        assert searcher._storage is mock_storage
        assert searcher._dense_weight == 0.8
        assert searcher._sparse_weight == 0.2

    def test_init_default_weights(self, mock_storage: MagicMock) -> None:
        """Test Searcher default weights."""
        searcher = Searcher(mock_storage)

        assert searcher._dense_weight == 0.7
        assert searcher._sparse_weight == 0.3

    def test_search_empty_query(self, searcher: Searcher) -> None:
        """Test search with empty query raises error."""
        with pytest.raises(SearchError, match="Query cannot be empty"):
            searcher.search("")

    def test_search_whitespace_query(self, searcher: Searcher) -> None:
        """Test search with whitespace-only query raises error."""
        with pytest.raises(SearchError, match="Query cannot be empty"):
            searcher.search("   ")

    @patch("vault_tools.lib.embeddings.embed_query")
    def test_search_no_results(
        self,
        mock_embed: MagicMock,
        searcher: Searcher,
        mock_storage: MagicMock,
        mock_embedding_result: MagicMock,
    ) -> None:
        """Test search returns empty list when no results."""
        mock_embed.return_value = mock_embedding_result
        mock_storage.search_similar.return_value = []

        results = searcher.search("nonexistent query")

        assert results == []
        mock_embed.assert_called_once_with("nonexistent query")

    @patch("vault_tools.lib.embeddings.embed_query")
    def test_search_basic(
        self,
        mock_embed: MagicMock,
        searcher: Searcher,
        mock_storage: MagicMock,
        mock_embedding_result: MagicMock,
    ) -> None:
        """Test basic search returns results."""
        mock_embed.return_value = mock_embedding_result

        # Mock storage results
        mock_storage.search_similar.return_value = [
            {
                "document_id": "doc1",
                "path": "todos/test.md",
                "title": "Test Todo",
                "doc_type": "todo",
                "content": "Test content for search",
                "similarity": 0.9,
                "chunk_type": "document",
            }
        ]
        mock_storage.get_document.return_value = {
            "id": "doc1",
            "frontmatter": '{"status": "offen", "prioritaet": "hoch"}',
        }
        mock_storage.get_chunks_for_document.return_value = [
            {
                "content": "Test content for search",
                "sparse_embedding": {"test": 0.5, "content": 0.3},
            }
        ]

        results = searcher.search("test query", limit=10)

        assert len(results) == 1
        assert results[0].document_id == "doc1"
        assert results[0].title == "Test Todo"
        assert results[0].dense_score == 0.9

    @patch("vault_tools.lib.embeddings.embed_query")
    def test_search_with_filters(
        self,
        mock_embed: MagicMock,
        searcher: Searcher,
        mock_storage: MagicMock,
        mock_embedding_result: MagicMock,
    ) -> None:
        """Test search with filters."""
        mock_embed.return_value = mock_embedding_result

        # Two results, one should be filtered out
        mock_storage.search_similar.return_value = [
            {
                "document_id": "doc1",
                "path": "todos/open.md",
                "title": "Open Todo",
                "doc_type": "todo",
                "content": "Open task content",
                "similarity": 0.9,
                "chunk_type": "document",
            },
            {
                "document_id": "doc2",
                "path": "todos/done.md",
                "title": "Done Todo",
                "doc_type": "todo",
                "content": "Done task content",
                "similarity": 0.85,
                "chunk_type": "document",
            },
        ]

        mock_storage.get_document.side_effect = [
            {"id": "doc1", "frontmatter": '{"status": "offen"}'},
            {"id": "doc2", "frontmatter": '{"status": "erledigt"}'},
        ]
        mock_storage.get_chunks_for_document.return_value = []

        # Filter for open todos only
        filters = SearchFilters(status=TodoStatus.OFFEN)
        results = searcher.search("task", filters=filters)

        assert len(results) == 1
        assert results[0].document_id == "doc1"

    @patch("vault_tools.lib.embeddings.embed_query")
    def test_search_with_priority_filter(
        self,
        mock_embed: MagicMock,
        searcher: Searcher,
        mock_storage: MagicMock,
        mock_embedding_result: MagicMock,
    ) -> None:
        """Test search with priority filter."""
        mock_embed.return_value = mock_embedding_result

        mock_storage.search_similar.return_value = [
            {
                "document_id": "doc1",
                "path": "todos/high.md",
                "title": "High Priority",
                "doc_type": "todo",
                "content": "High priority task",
                "similarity": 0.9,
                "chunk_type": "document",
            },
            {
                "document_id": "doc2",
                "path": "todos/low.md",
                "title": "Low Priority",
                "doc_type": "todo",
                "content": "Low priority task",
                "similarity": 0.85,
                "chunk_type": "document",
            },
        ]

        mock_storage.get_document.side_effect = [
            {"id": "doc1", "frontmatter": '{"prioritaet": "hoch"}'},
            {"id": "doc2", "frontmatter": '{"prioritaet": "niedrig"}'},
        ]
        mock_storage.get_chunks_for_document.return_value = []

        # Filter for high priority min
        filters = SearchFilters(priority_min=TodoPrioritaet.HOCH)
        results = searcher.search("task", filters=filters)

        assert len(results) == 1
        assert results[0].document_id == "doc1"

    @patch("vault_tools.lib.embeddings.embed_query")
    def test_search_filters_archived(
        self,
        mock_embed: MagicMock,
        searcher: Searcher,
        mock_storage: MagicMock,
        mock_embedding_result: MagicMock,
    ) -> None:
        """Test search excludes archived by default."""
        mock_embed.return_value = mock_embedding_result

        mock_storage.search_similar.return_value = [
            {
                "document_id": "doc1",
                "path": "todos/active.md",
                "title": "Active",
                "doc_type": "todo",
                "content": "Active content",
                "similarity": 0.9,
                "chunk_type": "document",
            },
            {
                "document_id": "doc2",
                "path": "_archiv/todos/old.md",
                "title": "Archived",
                "doc_type": "todo",
                "content": "Archived content",
                "similarity": 0.85,
                "chunk_type": "document",
            },
        ]

        # Make get_document return a consistent mapping
        def mock_get_document(doc_id: str) -> dict[str, str]:
            return {"id": doc_id, "frontmatter": "{}"}

        mock_storage.get_document.side_effect = mock_get_document
        mock_storage.get_chunks_for_document.return_value = []

        # Default should exclude archived
        results = searcher.search("content")
        assert len(results) == 1
        assert results[0].document_id == "doc1"

        # With include_archived should include both
        filters = SearchFilters(include_archived=True)
        results = searcher.search("content", filters=filters)
        assert len(results) == 2

    def test_search_similar_not_found(self, searcher: Searcher, mock_storage: MagicMock) -> None:
        """Test search_similar with non-existent document."""
        mock_storage.get_document_by_path.return_value = None

        with pytest.raises(SearchError, match="Document not found"):
            searcher.search_similar("nonexistent.md")

    def test_search_similar_no_chunks(self, searcher: Searcher, mock_storage: MagicMock) -> None:
        """Test search_similar with document without chunks."""
        mock_storage.get_document_by_path.return_value = {"id": "doc1"}
        mock_storage.get_chunks_for_document.return_value = []

        with pytest.raises(SearchError, match="No chunks found"):
            searcher.search_similar("empty.md")

    def test_search_similar_no_embedding(self, searcher: Searcher, mock_storage: MagicMock) -> None:
        """Test search_similar with document without embeddings."""
        mock_storage.get_document_by_path.return_value = {"id": "doc1"}
        mock_storage.get_chunks_for_document.return_value = [{"content": "test", "embedding": None}]

        with pytest.raises(SearchError, match="No embeddings found"):
            searcher.search_similar("no-embedding.md")

    def test_search_similar_basic(
        self,
        searcher: Searcher,
        mock_storage: MagicMock,
        sample_embedding: npt.NDArray[np.float32],
    ) -> None:
        """Test basic search_similar."""
        mock_storage.get_document_by_path.return_value = {"id": "doc1"}
        mock_storage.get_chunks_for_document.return_value = [
            {
                "chunk_type": "document",
                "content": "source content",
                "embedding": sample_embedding.tolist(),
            }
        ]
        mock_storage.search_similar.return_value = [
            {
                "document_id": "doc2",
                "path": "similar.md",
                "title": "Similar Doc",
                "doc_type": "geschehnis",
                "content": "Similar content",
                "similarity": 0.85,
                "chunk_type": "document",
            }
        ]
        mock_storage.get_document.return_value = {"id": "doc2", "frontmatter": "{}"}

        results = searcher.search_similar("source.md", limit=5)

        assert len(results) == 1
        assert results[0].document_id == "doc2"
        assert results[0].score == 0.85

    def test_search_similar_excludes_self(
        self,
        searcher: Searcher,
        mock_storage: MagicMock,
        sample_embedding: npt.NDArray[np.float32],
    ) -> None:
        """Test search_similar excludes the source document."""
        mock_storage.get_document_by_path.return_value = {"id": "doc1"}
        mock_storage.get_chunks_for_document.return_value = [
            {
                "chunk_type": "document",
                "content": "source content",
                "embedding": sample_embedding.tolist(),
            }
        ]
        mock_storage.search_similar.return_value = [
            {
                "document_id": "doc1",  # Same as source
                "path": "source.md",
                "title": "Source",
                "doc_type": "todo",
                "content": "Source content",
                "similarity": 1.0,
                "chunk_type": "document",
            },
            {
                "document_id": "doc2",
                "path": "similar.md",
                "title": "Similar",
                "doc_type": "todo",
                "content": "Similar content",
                "similarity": 0.85,
                "chunk_type": "document",
            },
        ]
        mock_storage.get_document.return_value = {"id": "doc2", "frontmatter": "{}"}

        results = searcher.search_similar("source.md")

        # Should not include doc1 (self)
        assert len(results) == 1
        assert results[0].document_id == "doc2"


class TestSparseSimilarity:
    """Tests for sparse similarity computation."""

    def test_compute_sparse_similarity_no_overlap(self, searcher: Searcher) -> None:
        """Test sparse similarity with no overlapping terms."""
        query = {"alpha": 0.5, "beta": 0.3}
        doc = {"gamma": 0.6, "delta": 0.4}

        similarity = searcher._compute_sparse_similarity(query, doc)

        assert similarity == 0.0

    def test_compute_sparse_similarity_partial_overlap(self, searcher: Searcher) -> None:
        """Test sparse similarity with partial overlap."""
        query = {"alpha": 0.5, "beta": 0.3, "gamma": 0.2}
        doc = {"gamma": 0.6, "delta": 0.4}

        similarity = searcher._compute_sparse_similarity(query, doc)

        # gamma overlap: 0.2 * 0.6 = 0.12
        # normalized by query magnitude: sqrt(0.25 + 0.09 + 0.04) = sqrt(0.38) ≈ 0.616
        assert similarity > 0

    def test_compute_sparse_similarity_full_overlap(self, searcher: Searcher) -> None:
        """Test sparse similarity with full overlap."""
        query = {"alpha": 0.5, "beta": 0.5}
        doc = {"alpha": 0.5, "beta": 0.5}

        similarity = searcher._compute_sparse_similarity(query, doc)

        # Should be high similarity
        assert similarity > 0.5

    def test_compute_sparse_similarity_empty(self, searcher: Searcher) -> None:
        """Test sparse similarity with empty inputs."""
        assert searcher._compute_sparse_similarity({}, {}) == 0.0
        assert searcher._compute_sparse_similarity({"a": 0.5}, {}) == 0.0
        assert searcher._compute_sparse_similarity({}, {"a": 0.5}) == 0.0


class TestDateExtraction:
    """Tests for date extraction from frontmatter."""

    def test_extract_date_todo(self, searcher: Searcher) -> None:
        """Test date extraction for todo type."""
        fm = {"faellig": "2026-01-15"}
        result = searcher._extract_date(fm, "todo")
        assert result == date(2026, 1, 15)

    def test_extract_date_ereignis(self, searcher: Searcher) -> None:
        """Test date extraction for ereignis type."""
        fm = {"datum": "2026-02-20"}
        result = searcher._extract_date(fm, "ereignis")
        assert result == date(2026, 2, 20)

    def test_extract_date_daily_note(self, searcher: Searcher) -> None:
        """Test date extraction for daily note type."""
        fm = {"datum": date(2026, 3, 10)}
        result = searcher._extract_date(fm, "taegliche-notiz")
        assert result == date(2026, 3, 10)

    def test_extract_date_missing(self, searcher: Searcher) -> None:
        """Test date extraction when field is missing."""
        fm = {}
        assert searcher._extract_date(fm, "todo") is None
        assert searcher._extract_date(fm, "ereignis") is None

    def test_extract_date_invalid_format(self, searcher: Searcher) -> None:
        """Test date extraction with invalid format."""
        fm = {"faellig": "invalid-date"}
        assert searcher._extract_date(fm, "todo") is None


class TestReranking:
    """Tests for reranking functionality."""

    def test_rerank_boosts_title_matches(self, searcher: Searcher) -> None:
        """Test that title matches get boosted."""
        results = [
            SearchResult(
                document_id="doc1",
                path="a.md",
                title="Important Meeting Notes",
                doc_type="geschehnis",
                content="Some content without the search term",
                score=0.7,
                chunk_type="document",
            ),
            SearchResult(
                document_id="doc2",
                path="b.md",
                title="Random Document",
                doc_type="geschehnis",
                content="Some other content",
                score=0.72,  # Slightly higher but no match at all
                chunk_type="document",
            ),
        ]

        reranked = searcher._rerank(results, "meeting", top_k=2)

        # First result should be boosted because title contains "meeting"
        # doc1: 0.7 + 0.1 (title match) = 0.8
        # doc2: 0.72 (no matches) = 0.72
        assert reranked[0].document_id == "doc1"
        assert reranked[0].score > 0.7  # Score was boosted

    def test_rerank_boosts_content_matches(self, searcher: Searcher) -> None:
        """Test that exact content matches get boosted."""
        results = [
            SearchResult(
                document_id="doc1",
                path="a.md",
                title="Doc A",
                doc_type="geschehnis",
                content="This document discusses project planning",
                score=0.6,
                chunk_type="document",
            ),
            SearchResult(
                document_id="doc2",
                path="b.md",
                title="Doc B",
                doc_type="geschehnis",
                content="Other topic entirely",
                score=0.65,
                chunk_type="document",
            ),
        ]

        reranked = searcher._rerank(results, "project planning", top_k=2)

        # First result has both "project" and "planning"
        assert reranked[0].document_id == "doc1"


class TestPriorityOrder:
    """Tests for priority ordering constants."""

    def test_priority_order_values(self) -> None:
        """Test priority order values."""
        assert PRIORITY_ORDER[TodoPrioritaet.NIEDRIG] == 1
        assert PRIORITY_ORDER[TodoPrioritaet.MITTEL] == 2
        assert PRIORITY_ORDER[TodoPrioritaet.HOCH] == 3

    def test_priority_comparison(self) -> None:
        """Test priority comparisons work correctly."""
        assert PRIORITY_ORDER[TodoPrioritaet.HOCH] > PRIORITY_ORDER[TodoPrioritaet.MITTEL]
        assert PRIORITY_ORDER[TodoPrioritaet.MITTEL] > PRIORITY_ORDER[TodoPrioritaet.NIEDRIG]


class TestCreateSearcher:
    """Tests for create_searcher factory function."""

    def test_create_searcher(self, mock_storage: MagicMock) -> None:
        """Test create_searcher factory."""
        searcher = create_searcher(mock_storage)

        assert isinstance(searcher, Searcher)
        assert searcher._storage is mock_storage
