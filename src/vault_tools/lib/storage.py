"""PostgreSQL/pgvector storage abstraction for vault-tools."""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from vault_tools.lib.exceptions import StorageError
from vault_tools.lib.logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    import numpy.typing as npt

    from vault_tools.models.chunk import Chunk
    from vault_tools.models.document import Document

logger = get_logger(__name__)

# Current schema version
SCHEMA_VERSION = 1


def _sanitize_connection_string(conn_str: str) -> str:
    """Sanitize connection string for logging (hide credentials).

    Args:
        conn_str: PostgreSQL connection string

    Returns:
        Connection string with password masked
    """
    import re

    # Match postgresql://user:password@host pattern
    pattern = r"(postgresql://[^:]+:)([^@]+)(@.+)"
    match = re.match(pattern, conn_str)
    if match:
        return f"{match.group(1)}***{match.group(3)}"
    return conn_str[:30] + "..."


# Path to migrations directory
MIGRATIONS_DIR = Path(__file__).parent.parent.parent.parent / "sql" / "migrations"


class Storage:
    """PostgreSQL storage with pgvector support.

    Provides CRUD operations for documents and chunks with
    transactional guarantees.
    """

    def __init__(self, connection_string: str) -> None:
        """Initialize storage with database connection string.

        Args:
            connection_string: PostgreSQL connection URL
        """
        self._connection_string = connection_string
        self._conn: psycopg.Connection[dict[str, Any]] | None = None

    def connect(self) -> psycopg.Connection[dict[str, Any]]:
        """Establish database connection.

        Returns:
            Active database connection

        Raises:
            StorageError: If connection fails
        """
        if self._conn is not None and not self._conn.closed:
            # Check if connection is in a usable state
            # IDLE = ready, INTRANS = in transaction (ok), INERROR = aborted
            from psycopg import pq

            if self._conn.info.transaction_status == pq.TransactionStatus.INERROR:
                # Connection is in aborted state, close and reconnect
                logger.debug("connection_reset", reason="transaction_in_error_state")
                self._conn.close()
                self._conn = None
            else:
                return self._conn

        try:
            self._conn = psycopg.connect(
                self._connection_string,
                row_factory=dict_row,
                autocommit=False,
            )
            # Register pgvector type handler
            register_vector(self._conn)
            logger.debug(
                "database_connected",
                connection_string=_sanitize_connection_string(self._connection_string),
            )
            return self._conn
        except psycopg.Error as e:
            logger.error("database_connection_failed", error=str(e))
            raise StorageError(f"Failed to connect to database: {e}") from e

    def close(self) -> None:
        """Close database connection."""
        if self._conn is not None and not self._conn.closed:
            self._conn.close()
            self._conn = None
            logger.debug("database_disconnected")

    def is_available(self) -> bool:
        """Check if database is available.

        Returns:
            True if database is reachable and responding
        """
        try:
            conn = self.connect()
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            return True
        except (psycopg.Error, StorageError):
            return False

    @contextmanager
    def transaction(self) -> Generator[psycopg.Connection[dict[str, Any]]]:
        """Context manager for transactional operations.

        Automatically commits on success, rolls back on exception.

        Yields:
            Database connection within transaction

        Raises:
            StorageError: If transaction fails
        """
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error("transaction_rollback", error=str(e))
            if isinstance(e, StorageError):
                raise
            raise StorageError(f"Transaction failed: {e}") from e

    def init_schema(self) -> None:
        """Initialize database schema.

        Creates tables and indexes if they don't exist.

        Raises:
            StorageError: If schema initialization fails
        """
        migration_file = MIGRATIONS_DIR / "001_initial.sql"
        if not migration_file.exists():
            raise StorageError(f"Migration file not found: {migration_file}")

        try:
            with self.transaction() as conn, conn.cursor() as cur:
                sql = migration_file.read_text()
                cur.execute(sql)
            logger.info("schema_initialized", version=SCHEMA_VERSION)
        except psycopg.Error as e:
            raise StorageError(f"Schema initialization failed: {e}") from e

    def get_schema_version(self) -> int | None:
        """Get current schema version from database.

        Returns:
            Schema version number, or None if not initialized
        """
        try:
            conn = self.connect()
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(version) FROM schema_version")
                result = cur.fetchone()
                if result:
                    return result.get("max")
            return None
        except psycopg.Error:
            return None

    def upsert_document(self, doc: Document) -> None:
        """Insert or update a document.

        Args:
            doc: Document to upsert

        Raises:
            StorageError: If operation fails
        """
        with self.transaction() as conn:
            self._upsert_document_internal(conn, doc)

    def _upsert_document_internal(
        self, conn: psycopg.Connection[dict[str, Any]], doc: Document
    ) -> None:
        """Internal document upsert within existing transaction."""
        frontmatter_json = None
        if doc.frontmatter is not None:
            # Convert Pydantic model to dict if needed
            if hasattr(doc.frontmatter, "model_dump"):
                fm_dict = doc.frontmatter.model_dump(mode="json")
            else:
                fm_dict = dict(doc.frontmatter) if doc.frontmatter else {}
            frontmatter_json = json.dumps(fm_dict)

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO documents (
                    id, path, doc_type, title, content, frontmatter,
                    links, token_count, file_mtime, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    path = EXCLUDED.path,
                    doc_type = EXCLUDED.doc_type,
                    title = EXCLUDED.title,
                    content = EXCLUDED.content,
                    frontmatter = EXCLUDED.frontmatter,
                    links = EXCLUDED.links,
                    token_count = EXCLUDED.token_count,
                    file_mtime = EXCLUDED.file_mtime,
                    updated_at = NOW()
                """,
                (
                    doc.id,
                    str(doc.path),
                    doc.doc_type,
                    doc.title,
                    doc.content,
                    frontmatter_json,
                    doc.links if doc.links else None,
                    doc.token_count,
                    doc.file_mtime,
                ),
            )
        logger.debug("document_upserted", doc_id=doc.id)

    def upsert_chunks(self, chunks: Sequence[Chunk]) -> None:
        """Insert or update chunks.

        Args:
            chunks: Chunks to upsert

        Raises:
            StorageError: If operation fails
        """
        if not chunks:
            return

        with self.transaction() as conn:
            self._upsert_chunks_internal(conn, chunks)

    def _upsert_chunks_internal(
        self, conn: psycopg.Connection[dict[str, Any]], chunks: Sequence[Chunk]
    ) -> None:
        """Internal chunk upsert within existing transaction."""
        with conn.cursor() as cur:
            for chunk in chunks:
                # Convert embedding to list if numpy array
                embedding: list[float] | None = None
                if chunk.embedding is not None:
                    embedding = chunk.embedding.tolist()

                sparse_json = None
                if chunk.sparse_embedding:
                    sparse_json = json.dumps(chunk.sparse_embedding)

                if chunk.id is not None:
                    # Update existing chunk
                    cur.execute(
                        """
                        UPDATE chunks SET
                            content = %s,
                            embedding = %s,
                            sparse_embedding = %s,
                            token_count = %s
                        WHERE id = %s
                        """,
                        (
                            chunk.content,
                            embedding,
                            sparse_json,
                            chunk.token_count,
                            chunk.id,
                        ),
                    )
                else:
                    # Insert new chunk
                    cur.execute(
                        """
                        INSERT INTO chunks (
                            document_id, chunk_type, section_heading,
                            content, embedding, sparse_embedding, token_count
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            chunk.document_id,
                            chunk.chunk_type.value,
                            chunk.section_heading,
                            chunk.content,
                            embedding,
                            sparse_json,
                            chunk.token_count,
                        ),
                    )
                    result = cur.fetchone()
                    if result:
                        chunk.id = result["id"]

        logger.debug("chunks_upserted", count=len(chunks))

    def upsert_document_atomic(self, doc: Document, chunks: Sequence[Chunk]) -> None:
        """Atomically upsert document and its chunks.

        This ensures that a document and its chunks are always
        consistent - either both are updated or neither is.

        Args:
            doc: Document to upsert
            chunks: Chunks belonging to the document

        Raises:
            StorageError: If operation fails
        """
        with self.transaction() as conn:
            # Delete old chunks first (will be replaced)
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM chunks WHERE document_id = %s",
                    (doc.id,),
                )

            # Upsert document
            self._upsert_document_internal(conn, doc)

            # Insert new chunks
            if chunks:
                self._upsert_chunks_internal(conn, chunks)

        logger.info(
            "document_atomic_upsert",
            doc_id=doc.id,
            chunk_count=len(chunks),
        )

    def delete_document(self, doc_id: str) -> bool:
        """Delete a document and its chunks.

        Args:
            doc_id: Document ID to delete

        Returns:
            True if document was deleted, False if not found

        Raises:
            StorageError: If operation fails
        """
        with self.transaction() as conn, conn.cursor() as cur:
            # Chunks are deleted via CASCADE
            cur.execute(
                "DELETE FROM documents WHERE id = %s RETURNING id",
                (doc_id,),
            )
            result = cur.fetchone()
            deleted = result is not None

        if deleted:
            logger.info("document_deleted", doc_id=doc_id)
        return deleted

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        """Get a document by ID.

        Args:
            doc_id: Document ID

        Returns:
            Document data as dict, or None if not found
        """
        conn = self.connect()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, path, doc_type, title, content, frontmatter,
                       links, token_count, file_mtime, indexed_at, updated_at
                FROM documents
                WHERE id = %s
                """,
                (doc_id,),
            )
            result = cur.fetchone()
            if result:
                return dict(result)
            return None

    def get_document_by_path(self, path: str | Path) -> dict[str, Any] | None:
        """Get a document by path.

        Args:
            path: Document path (relative to vault)

        Returns:
            Document data as dict, or None if not found
        """
        conn = self.connect()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, path, doc_type, title, content, frontmatter,
                       links, token_count, file_mtime, indexed_at, updated_at
                FROM documents
                WHERE path = %s
                """,
                (str(path),),
            )
            result = cur.fetchone()
            if result:
                return dict(result)
            return None

    def get_chunks_for_document(self, doc_id: str) -> list[dict[str, Any]]:
        """Get all chunks for a document.

        Args:
            doc_id: Document ID

        Returns:
            List of chunk data dicts
        """
        conn = self.connect()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, document_id, chunk_type, section_heading,
                       content, embedding, sparse_embedding, token_count, created_at
                FROM chunks
                WHERE document_id = %s
                ORDER BY id
                """,
                (doc_id,),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_all_document_ids(self) -> list[str]:
        """Get all document IDs.

        Returns:
            List of document IDs
        """
        conn = self.connect()
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM documents ORDER BY id")
            return [row["id"] for row in cur.fetchall()]

    def get_documents_by_type(self, doc_type: str) -> list[dict[str, Any]]:
        """Get all documents of a specific type.

        Args:
            doc_type: Document type (todo, ereignis, etc.)

        Returns:
            List of document data dicts
        """
        conn = self.connect()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, path, doc_type, title, content, frontmatter,
                       links, token_count, file_mtime, indexed_at, updated_at
                FROM documents
                WHERE doc_type = %s
                ORDER BY updated_at DESC
                """,
                (doc_type,),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_document_mtime(self, doc_id: str) -> datetime | None:
        """Get document's file modification time.

        Used for incremental indexing to check if document needs update.

        Args:
            doc_id: Document ID

        Returns:
            File modification time, or None if not found
        """
        conn = self.connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT file_mtime FROM documents WHERE id = %s",
                (doc_id,),
            )
            result = cur.fetchone()
            if result:
                return result.get("file_mtime")
            return None

    def search_similar(
        self,
        embedding: npt.NDArray[np.float32],
        limit: int = 10,
        doc_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search for similar chunks using vector similarity.

        Args:
            embedding: Query embedding (1024 dimensions)
            limit: Maximum results to return
            doc_type: Optional filter by document type

        Returns:
            List of chunk data with similarity scores
        """
        conn = self.connect()
        embedding_list = embedding.tolist()

        with conn.cursor() as cur:
            if doc_type:
                cur.execute(
                    """
                    SELECT c.id, c.document_id, c.chunk_type, c.section_heading,
                           c.content, c.token_count,
                           1 - (c.embedding <=> %s::vector) as similarity,
                           d.title, d.path, d.doc_type
                    FROM chunks c
                    JOIN documents d ON c.document_id = d.id
                    WHERE d.doc_type = %s AND c.embedding IS NOT NULL
                    ORDER BY c.embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (embedding_list, doc_type, embedding_list, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT c.id, c.document_id, c.chunk_type, c.section_heading,
                           c.content, c.token_count,
                           1 - (c.embedding <=> %s::vector) as similarity,
                           d.title, d.path, d.doc_type
                    FROM chunks c
                    JOIN documents d ON c.document_id = d.id
                    WHERE c.embedding IS NOT NULL
                    ORDER BY c.embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (embedding_list, embedding_list, limit),
                )
            return [dict(row) for row in cur.fetchall()]

    def get_stats(self) -> dict[str, Any]:
        """Get index statistics.

        Returns:
            Dictionary with document counts, chunk counts, etc.
        """
        conn = self.connect()
        with conn.cursor() as cur:
            # Total documents
            cur.execute("SELECT COUNT(*) as count FROM documents")
            result = cur.fetchone()
            doc_count = result["count"] if result else 0

            # Documents by type
            cur.execute(
                """
                SELECT doc_type, COUNT(*) as count
                FROM documents
                GROUP BY doc_type
                ORDER BY doc_type
                """
            )
            docs_by_type = {row["doc_type"]: row["count"] for row in cur.fetchall()}

            # Total chunks
            cur.execute("SELECT COUNT(*) as count FROM chunks")
            result = cur.fetchone()
            chunk_count = result["count"] if result else 0

            # Chunks with embeddings
            cur.execute("SELECT COUNT(*) as count FROM chunks WHERE embedding IS NOT NULL")
            result = cur.fetchone()
            embedded_count = result["count"] if result else 0

            # Schema version
            schema_version = self.get_schema_version()

            return {
                "documents": doc_count,
                "documents_by_type": docs_by_type,
                "chunks": chunk_count,
                "chunks_with_embeddings": embedded_count,
                "schema_version": schema_version,
            }

    def clear_all(self) -> None:
        """Delete all documents and chunks.

        Use with caution!

        Raises:
            StorageError: If operation fails
        """
        with self.transaction() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM chunks")
            cur.execute("DELETE FROM documents")
        logger.warning("storage_cleared")


def create_storage(connection_string: str) -> Storage:
    """Create and connect a Storage instance.

    Args:
        connection_string: PostgreSQL connection URL

    Returns:
        Connected Storage instance
    """
    storage = Storage(connection_string)
    storage.connect()
    return storage
