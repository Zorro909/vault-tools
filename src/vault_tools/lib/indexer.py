"""Index-Builder for vault-tools.

Scans the vault, creates embeddings, and stores them in pgvector.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vault_tools.lib.config import Settings
from vault_tools.lib.embeddings import embed_texts
from vault_tools.lib.exceptions import EmbeddingError
from vault_tools.lib.logging import get_logger
from vault_tools.lib.parser import parse_file
from vault_tools.lib.storage import Storage
from vault_tools.models.chunk import Chunk, ChunkType
from vault_tools.models.document import Document

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

logger = get_logger(__name__)

# Default chunk threshold for dual chunking strategy
DEFAULT_CHUNK_THRESHOLD = 400


@dataclass
class IndexStats:
    """Statistics about the index."""

    documents_total: int = 0
    documents_indexed: int = 0
    documents_skipped: int = 0
    documents_failed: int = 0
    chunks_created: int = 0
    embeddings_generated: int = 0
    documents_by_type: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON output."""
        return {
            "documents_total": self.documents_total,
            "documents_indexed": self.documents_indexed,
            "documents_skipped": self.documents_skipped,
            "documents_failed": self.documents_failed,
            "chunks_created": self.chunks_created,
            "embeddings_generated": self.embeddings_generated,
            "documents_by_type": self.documents_by_type,
            "errors": self.errors,
        }


class Indexer:
    """Index builder for the vault.

    Scans markdown files, creates chunks, generates embeddings,
    and stores everything in the database.
    """

    def __init__(
        self,
        storage: Storage,
        settings: Settings,
        *,
        chunk_threshold: int | None = None,
    ) -> None:
        """Initialize the indexer.

        Args:
            storage: Database storage instance
            settings: Application settings
            chunk_threshold: Override token threshold for dual chunking
        """
        self._storage = storage
        self._settings = settings
        self._chunk_threshold = chunk_threshold or settings.index.chunk_threshold
        self._vault_path = settings.vault.path
        self._exclude_folders = set(settings.vault.exclude)

    def build_index(
        self,
        folders: Sequence[str] | None = None,
        *,
        incremental: bool = False,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> IndexStats:
        """Build or update the search index.

        Args:
            folders: Optional list of specific folders to index.
                     If None, indexes all vault folders.
            incremental: If True, only index changed files.
            progress_callback: Optional callback(current, total, status) for progress.

        Returns:
            IndexStats with indexing results
        """
        stats = IndexStats()

        # Determine which folders to scan
        if folders:
            scan_folders = [self._vault_path / f for f in folders]
        else:
            scan_folders = self._get_indexable_folders()

        # Collect all markdown files
        all_files: list[Path] = []
        for folder in scan_folders:
            if folder.exists():
                all_files.extend(folder.rglob("*.md"))

        stats.documents_total = len(all_files)
        logger.info(
            "index_scan_started",
            total_files=stats.documents_total,
            folders=[str(f) for f in scan_folders],
            incremental=incremental,
        )

        if progress_callback:
            progress_callback(0, stats.documents_total, "Scanning files...")

        # Process each file
        for i, file_path in enumerate(all_files):
            try:
                result = self._index_file(file_path, incremental=incremental)

                if result == "indexed":
                    stats.documents_indexed += 1
                    doc_type = self._get_doc_type_from_path(file_path)
                    stats.documents_by_type[doc_type] = stats.documents_by_type.get(doc_type, 0) + 1
                elif result == "skipped":
                    stats.documents_skipped += 1

            except Exception as e:
                stats.documents_failed += 1
                error_msg = f"{file_path}: {e}"
                stats.errors.append(error_msg)
                logger.warning("index_file_failed", path=str(file_path), error=str(e))

            if progress_callback:
                progress_callback(
                    i + 1,
                    stats.documents_total,
                    f"Indexing {file_path.name}",
                )

        # Calculate totals from storage
        storage_stats = self._storage.get_stats()
        stats.chunks_created = storage_stats.get("chunks", 0)
        stats.embeddings_generated = storage_stats.get("chunks_with_embeddings", 0)

        logger.info(
            "index_build_complete",
            indexed=stats.documents_indexed,
            skipped=stats.documents_skipped,
            failed=stats.documents_failed,
            chunks=stats.chunks_created,
        )

        return stats

    def index_document(self, path: Path) -> Document:
        """Index a single document.

        Args:
            path: Path to the markdown file (absolute or relative to vault)

        Returns:
            The indexed Document

        Raises:
            ParseError: If file cannot be parsed
            EmbeddingError: If embedding generation fails
            StorageError: If database operations fail
        """
        # Resolve path
        if not path.is_absolute():
            path = self._vault_path / path

        # Parse document
        doc = parse_file(path, self._vault_path)

        # Create chunks
        chunks = self.create_chunks(doc)

        # Generate embeddings for chunks
        if chunks:
            chunk_texts = [c.content for c in chunks]
            try:
                embeddings = embed_texts(
                    chunk_texts,
                    batch_size=self._settings.embedding.batch_size,
                    device=self._settings.embedding.device,
                )

                # Assign embeddings to chunks
                for j, chunk in enumerate(chunks):
                    chunk.embedding = embeddings.get_dense(j)
                    chunk.sparse_embedding = embeddings.get_sparse(j)

            except EmbeddingError:
                logger.warning(
                    "embedding_generation_failed",
                    doc_id=doc.id,
                    chunk_count=len(chunks),
                )
                raise

        # Store document and chunks atomically
        self._storage.upsert_document_atomic(doc, chunks)

        logger.debug(
            "document_indexed",
            doc_id=doc.id,
            chunks=len(chunks),
        )

        return doc

    def should_chunk_dual(self, doc: Document) -> bool:
        """Determine if document should use dual chunking strategy.

        Documents with more tokens than the threshold should be
        chunked both as a whole document and by sections.

        Args:
            doc: The document to check

        Returns:
            True if dual chunking should be used
        """
        return doc.token_count > self._chunk_threshold

    def create_chunks(self, doc: Document) -> list[Chunk]:
        """Create chunks for a document.

        Uses the dual chunking strategy:
        - Documents under threshold: single document chunk
        - Documents over threshold: document chunk + section chunks

        Args:
            doc: The document to chunk

        Returns:
            List of Chunk objects
        """
        chunks: list[Chunk] = []

        # Always create a document-level chunk
        doc_chunk = Chunk(
            document_id=doc.id,
            chunk_type=ChunkType.DOCUMENT,
            content=doc.content,
            token_count=doc.token_count,
        )
        chunks.append(doc_chunk)

        # For large documents, also create section chunks
        if self.should_chunk_dual(doc) and doc.sections:
            for section in doc.sections:
                # Skip very small sections
                section_tokens = len(section.content) // 4
                if section_tokens < 50:  # Skip sections under 50 tokens
                    continue

                section_content = f"## {section.heading}\n\n{section.content}"
                section_chunk = Chunk(
                    document_id=doc.id,
                    chunk_type=ChunkType.SECTION,
                    content=section_content,
                    section_heading=section.heading,
                    token_count=len(section_content) // 4,
                )
                chunks.append(section_chunk)

        logger.debug(
            "chunks_created",
            doc_id=doc.id,
            total_chunks=len(chunks),
            dual_chunking=self.should_chunk_dual(doc),
        )

        return chunks

    def get_stats(self) -> dict[str, Any]:
        """Get index statistics from storage.

        Returns:
            Dictionary with statistics
        """
        return self._storage.get_stats()

    def clear_index(self) -> None:
        """Clear all indexed data.

        Warning: This deletes all documents and chunks!
        """
        self._storage.clear_all()
        logger.warning("index_cleared")

    def _index_file(self, path: Path, *, incremental: bool = False) -> str:
        """Index a single file.

        Args:
            path: Path to the file
            incremental: If True, skip unchanged files

        Returns:
            "indexed", "skipped", or "failed"
        """
        # Check if file should be excluded
        if self._is_excluded(path):
            return "skipped"

        # Parse document to get ID
        doc = parse_file(path, self._vault_path)

        # Incremental check: skip if file hasn't changed
        if incremental:
            stored_mtime = self._storage.get_document_mtime(doc.id)
            # Allow 1 second tolerance for filesystem precision
            if (
                stored_mtime
                and doc.file_mtime
                and abs((stored_mtime - doc.file_mtime).total_seconds()) < 1
            ):
                logger.debug("skipped_unchanged", doc_id=doc.id)
                return "skipped"

        # Create chunks and embeddings
        chunks = self.create_chunks(doc)

        if chunks:
            chunk_texts = [c.content for c in chunks]
            try:
                embeddings = embed_texts(
                    chunk_texts,
                    batch_size=self._settings.embedding.batch_size,
                    device=self._settings.embedding.device,
                )

                for j, chunk in enumerate(chunks):
                    chunk.embedding = embeddings.get_dense(j)
                    chunk.sparse_embedding = embeddings.get_sparse(j)

            except EmbeddingError:
                logger.warning(
                    "embedding_generation_failed",
                    doc_id=doc.id,
                    chunk_count=len(chunks),
                )
                raise

        # Store atomically
        self._storage.upsert_document_atomic(doc, chunks)

        return "indexed"

    def _get_indexable_folders(self) -> list[Path]:
        """Get list of folders that should be indexed.

        Returns:
            List of folder paths
        """
        folders = self._settings.vault.folders
        return [
            self._vault_path / folders.todos,
            self._vault_path / folders.ereignisse,
            self._vault_path / folders.geschehnisse,
            self._vault_path / folders.daily,
        ]

    def _is_excluded(self, path: Path) -> bool:
        """Check if a path should be excluded from indexing.

        Args:
            path: Path to check

        Returns:
            True if path should be excluded
        """
        try:
            relative = path.relative_to(self._vault_path)
        except ValueError:
            return False

        # Check if any part of the path is in exclude list
        for part in relative.parts:
            if part in self._exclude_folders:
                return True
            # Also exclude hidden folders
            if part.startswith("."):
                return True

        return False

    def _get_doc_type_from_path(self, path: Path) -> str:
        """Get document type from path.

        Args:
            path: Path to the file

        Returns:
            Document type string
        """
        from vault_tools.lib.parser import detect_doc_type

        try:
            relative = path.relative_to(self._vault_path)
            return detect_doc_type(relative)
        except ValueError:
            return "unknown"


def create_indexer(storage: Storage, settings: Settings) -> Indexer:
    """Create an Indexer instance.

    Args:
        storage: Database storage instance
        settings: Application settings

    Returns:
        Configured Indexer instance
    """
    return Indexer(storage, settings)
