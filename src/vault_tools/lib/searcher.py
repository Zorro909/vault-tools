"""Semantic search module for vault-tools."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

import numpy as np

from vault_tools.lib.exceptions import SearchError
from vault_tools.lib.logging import get_logger
from vault_tools.models.frontmatter import TodoPrioritaet, TodoStatus

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

    from vault_tools.lib.config import Settings
    from vault_tools.lib.storage import Storage

logger = get_logger(__name__)


# Priority ordering for comparisons
PRIORITY_ORDER = {
    TodoPrioritaet.NIEDRIG: 1,
    TodoPrioritaet.MITTEL: 2,
    TodoPrioritaet.HOCH: 3,
}


@dataclass
class SearchFilters:
    """Filters for search queries.

    Supports filtering by document type, status, priority, and date ranges.
    """

    doc_type: str | None = None
    """Filter by document type (todo, ereignis, geschehnis, taegliche-notiz)."""

    status: TodoStatus | None = None
    """Filter by todo status (offen, erledigt)."""

    priority: TodoPrioritaet | None = None
    """Filter by exact priority."""

    priority_min: TodoPrioritaet | None = None
    """Filter by minimum priority (inclusive)."""

    priority_max: TodoPrioritaet | None = None
    """Filter by maximum priority (inclusive)."""

    date_exact: date | None = None
    """Filter by exact date."""

    date_from: date | None = None
    """Filter by start date (inclusive)."""

    date_to: date | None = None
    """Filter by end date (inclusive)."""

    include_archived: bool = False
    """Whether to include archived documents."""

    def has_filters(self) -> bool:
        """Check if any filters are set."""
        return any(
            [
                self.doc_type,
                self.status,
                self.priority,
                self.priority_min,
                self.priority_max,
                self.date_exact,
                self.date_from,
                self.date_to,
                # include_archived doesn't count as a filter
            ]
        )


@dataclass
class SearchResult:
    """A single search result with metadata and scores."""

    document_id: str
    """Document ID."""

    path: str
    """Path to the document."""

    title: str
    """Document title."""

    doc_type: str
    """Document type."""

    content: str
    """Chunk content that matched."""

    score: float
    """Combined relevance score (0-1)."""

    chunk_type: str
    """Type of chunk (document or section)."""

    section_heading: str | None = None
    """Section heading if chunk is a section."""

    start_line: int | None = None
    """Start line number for section chunks (1-indexed)."""

    end_line: int | None = None
    """End line number for section chunks (1-indexed)."""

    frontmatter: dict[str, Any] = field(default_factory=dict)
    """Document frontmatter."""

    dense_score: float = 0.0
    """Dense (vector) similarity score."""

    sparse_score: float = 0.0
    """Sparse (lexical) similarity score."""

    def to_dict(self, *, include_content: bool = True) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization.

        Args:
            include_content: Whether to include the content field.
                            Defaults to True for backwards compatibility.
        """
        result: dict[str, Any] = {
            "document_id": self.document_id,
            "path": self.path,
            "title": self.title,
            "doc_type": self.doc_type,
            "score": round(self.score, 4),
            "chunk_type": self.chunk_type,
        }

        if self.section_heading:
            result["section_heading"] = self.section_heading

        # Include line numbers for sections (not full documents)
        if self.start_line is not None:
            result["start_line"] = self.start_line
        if self.end_line is not None:
            result["end_line"] = self.end_line

        if include_content:
            result["content"] = self.content

        result["frontmatter"] = self.frontmatter
        result["dense_score"] = round(self.dense_score, 4)
        result["sparse_score"] = round(self.sparse_score, 4)

        return result


class Searcher:
    """Hybrid semantic search with filtering and reranking."""

    def __init__(
        self,
        storage: Storage,
        *,
        dense_weight: float = 0.7,
        sparse_weight: float = 0.3,
        settings: Settings | None = None,
    ) -> None:
        """Initialize searcher.

        Args:
            storage: Storage instance for database access
            dense_weight: Weight for dense (vector) scores in hybrid search
            sparse_weight: Weight for sparse (lexical) scores in hybrid search
            settings: Optional settings for daemon-aware embedding
        """
        self._storage = storage
        self._dense_weight = dense_weight
        self._sparse_weight = sparse_weight
        self._settings = settings

    def search(
        self,
        query: str,
        filters: SearchFilters | None = None,
        limit: int = 10,
        *,
        rerank: bool = True,
    ) -> list[SearchResult]:
        """Search for documents matching the query.

        Uses hybrid retrieval combining dense (vector) and sparse (lexical)
        scores, then optionally reranks results for better precision.

        Args:
            query: Search query text
            filters: Optional filters to apply
            limit: Maximum number of results
            rerank: Whether to rerank results (improves precision)

        Returns:
            List of SearchResult objects sorted by relevance

        Raises:
            SearchError: If search fails
        """
        if not query.strip():
            raise SearchError("Query cannot be empty")

        filters = filters or SearchFilters()
        logger.info(
            "search_started",
            query=query[:50],
            has_filters=filters.has_filters(),
            limit=limit,
        )

        try:
            # Generate query embedding (use daemon if settings provided)
            if self._settings is not None:
                from vault_tools.lib.embeddings import embed_query_with_daemon

                embedding_result = embed_query_with_daemon(query, self._settings)
            else:
                from vault_tools.lib.embeddings import embed_query

                embedding_result = embed_query(query)
            query_embedding = embedding_result.dense[0]
            query_sparse = embedding_result.sparse[0] if embedding_result.sparse else {}

            # Perform dense search with larger limit for filtering
            # We fetch more results than needed to account for filtering
            fetch_limit = min(limit * 5, 100)
            raw_results = self._search_dense(
                query_embedding,
                filters.doc_type,
                fetch_limit,
            )

            if not raw_results:
                logger.debug("search_no_results", query=query[:50])
                return []

            # Convert to SearchResult objects
            results = self._build_results(raw_results)

            # Apply filters (always run for archived filtering)
            results = self._apply_filters(results, filters)

            # Compute sparse scores and hybrid ranking
            results = self._compute_hybrid_scores(results, query_sparse)

            # Sort by combined score
            results.sort(key=lambda r: r.score, reverse=True)

            # Rerank if requested and we have enough results
            if rerank and len(results) > 1:
                results = self._rerank(results, query, min(50, len(results)))

            # Apply limit
            results = results[:limit]

            logger.info("search_completed", query=query[:50], result_count=len(results))
            return results

        except Exception as e:
            logger.error("search_failed", query=query[:50], error=str(e))
            raise SearchError(f"Search failed: {e}") from e

    def search_similar(
        self,
        doc_path: str,
        limit: int = 10,
        *,
        exclude_self: bool = True,
    ) -> list[SearchResult]:
        """Find documents similar to a given document.

        Args:
            doc_path: Path to the document to find similar documents for
            limit: Maximum number of results
            exclude_self: Whether to exclude the source document

        Returns:
            List of SearchResult objects sorted by similarity

        Raises:
            SearchError: If search fails or document not found
        """
        logger.info("search_similar_started", doc_path=doc_path, limit=limit)

        try:
            # Get the source document
            doc = self._storage.get_document_by_path(doc_path)
            if not doc:
                raise SearchError(f"Document not found: {doc_path}")

            doc_id = doc["id"]

            # Get chunks for this document
            chunks = self._storage.get_chunks_for_document(doc_id)
            if not chunks:
                raise SearchError(f"No chunks found for document: {doc_path}")

            # Use the document chunk's embedding if available,
            # otherwise use the first chunk
            source_embedding = None
            for chunk in chunks:
                if chunk.get("embedding") is not None:
                    if chunk["chunk_type"] == "document":
                        source_embedding = np.array(chunk["embedding"], dtype=np.float32)
                        break
                    elif source_embedding is None:
                        source_embedding = np.array(chunk["embedding"], dtype=np.float32)

            if source_embedding is None:
                raise SearchError(f"No embeddings found for document: {doc_path}")

            # Search for similar
            fetch_limit = limit + 5 if exclude_self else limit
            raw_results = self._search_dense(source_embedding, None, fetch_limit)

            # Build results
            results = self._build_results(raw_results)

            # Exclude self if requested
            if exclude_self:
                results = [r for r in results if r.document_id != doc_id]

            # The dense score is already the similarity score
            for result in results:
                result.score = result.dense_score

            # Sort and limit
            results.sort(key=lambda r: r.score, reverse=True)
            results = results[:limit]

            logger.info(
                "search_similar_completed",
                doc_path=doc_path,
                result_count=len(results),
            )
            return results

        except SearchError:
            raise
        except Exception as e:
            logger.error("search_similar_failed", doc_path=doc_path, error=str(e))
            raise SearchError(f"Similar search failed: {e}") from e

    def _search_dense(
        self,
        embedding: npt.NDArray[np.float32],
        doc_type: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        """Perform dense vector search.

        Args:
            embedding: Query embedding
            doc_type: Optional document type filter
            limit: Maximum results

        Returns:
            Raw results from storage
        """
        return self._storage.search_similar(embedding, limit=limit, doc_type=doc_type)

    def _build_results(self, raw_results: Sequence[dict[str, Any]]) -> list[SearchResult]:
        """Build SearchResult objects from raw database results.

        Args:
            raw_results: Raw results from storage

        Returns:
            List of SearchResult objects
        """
        results = []
        seen_docs: set[str] = set()

        for row in raw_results:
            doc_id = row["document_id"]

            # Get frontmatter from document if not already cached
            if doc_id not in seen_docs:
                seen_docs.add(doc_id)

            # Get document for frontmatter
            doc = self._storage.get_document(doc_id)
            frontmatter: dict[str, Any] = {}
            if doc and doc.get("frontmatter"):
                fm = doc["frontmatter"]
                frontmatter = json.loads(fm) if isinstance(fm, str) else fm

            result = SearchResult(
                document_id=doc_id,
                path=row["path"],
                title=row["title"],
                doc_type=row["doc_type"],
                content=row["content"],
                score=float(row.get("similarity", 0.0)),
                chunk_type=row["chunk_type"],
                section_heading=row.get("section_heading"),
                frontmatter=frontmatter,
                dense_score=float(row.get("similarity", 0.0)),
            )
            results.append(result)

        return results

    def _apply_filters(
        self,
        results: list[SearchResult],
        filters: SearchFilters,
    ) -> list[SearchResult]:
        """Apply filters to search results.

        Args:
            results: Results to filter
            filters: Filters to apply

        Returns:
            Filtered results
        """
        filtered = []

        for result in results:
            # Document type filter (already applied in dense search if set)
            if filters.doc_type and result.doc_type != filters.doc_type:
                continue

            # Archived filter - check path
            if not filters.include_archived and "_archiv" in result.path:
                continue

            # Todo-specific filters
            if result.doc_type == "todo":
                fm = result.frontmatter

                # Status filter
                if filters.status:
                    fm_status = fm.get("status")
                    if fm_status != filters.status.value:
                        continue

                # Priority filters
                fm_priority_str = fm.get("prioritaet")
                if fm_priority_str:
                    try:
                        fm_priority = TodoPrioritaet(fm_priority_str)
                        fm_priority_level = PRIORITY_ORDER.get(fm_priority, 2)
                    except ValueError:
                        fm_priority_level = 2  # Default to medium

                    if filters.priority and fm_priority_str != filters.priority.value:
                        continue

                    if filters.priority_min:
                        min_level = PRIORITY_ORDER.get(filters.priority_min, 1)
                        if fm_priority_level < min_level:
                            continue

                    if filters.priority_max:
                        max_level = PRIORITY_ORDER.get(filters.priority_max, 3)
                        if fm_priority_level > max_level:
                            continue

            # Date filters - apply to all document types with date fields
            fm = result.frontmatter
            doc_date = self._extract_date(fm, result.doc_type)

            if doc_date:
                if filters.date_exact and doc_date != filters.date_exact:
                    continue

                if filters.date_from and doc_date < filters.date_from:
                    continue

                if filters.date_to and doc_date > filters.date_to:
                    continue
            elif filters.date_exact or filters.date_from or filters.date_to:
                # If date filter is set but document has no date, exclude it
                continue

            filtered.append(result)

        return filtered

    def _extract_date(self, frontmatter: dict[str, Any], doc_type: str) -> date | None:
        """Extract the primary date from frontmatter.

        Args:
            frontmatter: Frontmatter dictionary
            doc_type: Document type

        Returns:
            Date if found, None otherwise
        """
        date_field = None

        # Determine which field to use based on doc_type
        if doc_type == "todo":
            date_field = frontmatter.get("faellig")
        elif doc_type in ("ereignis", "geschehnis", "taegliche-notiz"):
            date_field = frontmatter.get("datum")

        if date_field is None:
            return None

        if isinstance(date_field, date):
            return date_field

        if isinstance(date_field, str):
            try:
                # Try ISO format first
                from datetime import datetime as dt

                return dt.fromisoformat(date_field.replace("Z", "+00:00")).date()
            except ValueError:
                return None

        return None

    def _compute_hybrid_scores(
        self,
        results: list[SearchResult],
        query_sparse: dict[str, float],
    ) -> list[SearchResult]:
        """Compute hybrid scores combining dense and sparse similarities.

        Args:
            results: Results with dense scores
            query_sparse: Sparse query embedding

        Returns:
            Results with updated scores
        """
        if not query_sparse:
            # No sparse embedding, use dense only
            return results

        for result in results:
            # Compute sparse similarity
            # We need to get the sparse embedding for the chunk
            chunks = self._storage.get_chunks_for_document(result.document_id)
            chunk_sparse: dict[str, float] = {}

            for chunk in chunks:
                if chunk["content"] == result.content:
                    sparse_data = chunk.get("sparse_embedding")
                    if sparse_data:
                        if isinstance(sparse_data, str):
                            chunk_sparse = json.loads(sparse_data)
                        else:
                            chunk_sparse = sparse_data
                    break

            if chunk_sparse:
                # Compute overlap score
                result.sparse_score = self._compute_sparse_similarity(query_sparse, chunk_sparse)

            # Compute hybrid score
            result.score = (
                self._dense_weight * result.dense_score + self._sparse_weight * result.sparse_score
            )

        return results

    def _compute_sparse_similarity(
        self,
        query: dict[str, float],
        doc: dict[str, float],
    ) -> float:
        """Compute sparse similarity (lexical overlap).

        Uses a simple dot product of normalized term weights.

        Args:
            query: Query sparse embedding
            doc: Document sparse embedding

        Returns:
            Similarity score (0-1)
        """
        if not query or not doc:
            return 0.0

        # Find overlapping terms
        common_terms = set(query.keys()) & set(doc.keys())
        if not common_terms:
            return 0.0

        # Compute dot product
        score = sum(query[term] * doc[term] for term in common_terms)

        # Normalize by query magnitude
        query_norm = sum(v**2 for v in query.values()) ** 0.5
        if query_norm > 0:
            score /= query_norm

        return min(score, 1.0)

    def _rerank(
        self,
        results: list[SearchResult],
        query: str,
        top_k: int,
    ) -> list[SearchResult]:
        """Rerank results using cross-encoder model.

        Uses sparse embedding overlap as a lightweight reranking signal
        since we don't want to load a separate cross-encoder model.

        Args:
            results: Results to rerank
            query: Original query
            top_k: Number of results to rerank

        Returns:
            Reranked results
        """
        # Take top-k for reranking
        to_rerank = results[:top_k]
        rest = results[top_k:]

        # Simple reranking: boost exact term matches
        query_terms = set(query.lower().split())

        for result in to_rerank:
            # Count exact matches in content
            content_lower = result.content.lower()
            exact_matches = sum(1 for term in query_terms if term in content_lower)

            # Boost score based on exact matches
            if exact_matches > 0:
                boost = 0.05 * min(exact_matches, 5)
                result.score = min(result.score + boost, 1.0)

            # Boost title matches
            title_lower = result.title.lower()
            title_matches = sum(1 for term in query_terms if term in title_lower)
            if title_matches > 0:
                result.score = min(result.score + 0.1, 1.0)

        # Re-sort after reranking
        to_rerank.sort(key=lambda r: r.score, reverse=True)

        return to_rerank + rest


def create_searcher(
    storage: Storage,
    settings: Settings | None = None,
) -> Searcher:
    """Create a Searcher instance.

    Args:
        storage: Storage instance
        settings: Optional settings for daemon-aware embedding

    Returns:
        Configured Searcher instance
    """
    return Searcher(storage, settings=settings)
