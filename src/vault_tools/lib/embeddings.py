"""BGE-M3 embedding integration via sentence-transformers."""

from __future__ import annotations

import sys
import time
from typing import TYPE_CHECKING, Any

import numpy as np

from vault_tools.lib.exceptions import EmbeddingError
from vault_tools.lib.logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import numpy.typing as npt
    from sentence_transformers import SentenceTransformer

    from vault_tools.lib.config import Settings
    from vault_tools.models.chunk import EmbeddingResult

logger = get_logger(__name__)

# BGE-M3 model configuration
MODEL_NAME = "BAAI/bge-m3"
EMBEDDING_DIM = 1024
MAX_SEQ_LENGTH = 8192  # BGE-M3 supports up to 8192 tokens
MAX_SPARSE_TERMS = 100  # Limit sparse embedding vocabulary size

# Retry configuration
MAX_RETRIES = 3
RETRY_DELAY = 2.0  # seconds

# Global model cache
_model: SentenceTransformer | None = None


def load_model(
    device: str = "auto",
    *,
    show_progress: bool = True,
) -> SentenceTransformer:
    """Load BGE-M3 model (lazy, cached).

    The model is approximately 2GB and will be downloaded on first use.

    Args:
        device: Device to run on ('auto', 'cpu', 'cuda', 'mps')
        show_progress: Show download progress bar

    Returns:
        Loaded SentenceTransformer model

    Raises:
        EmbeddingError: If model loading fails
    """
    global _model

    if _model is not None:
        return _model

    try:
        # Import here to avoid slow imports when module loads
        from sentence_transformers import SentenceTransformer

        logger.info("loading_embedding_model", model=MODEL_NAME, device=device)

        # Determine device
        if device == "auto":
            import torch

            if torch.cuda.is_available():
                device = "cuda"
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cpu"

        logger.debug("embedding_device_selected", device=device)

        # Load model
        _model = SentenceTransformer(
            MODEL_NAME,
            device=device,
            trust_remote_code=True,
        )

        logger.info(
            "embedding_model_loaded",
            model=MODEL_NAME,
            device=device,
            embedding_dim=EMBEDDING_DIM,
        )
        return _model

    except Exception as e:
        logger.error("embedding_model_load_failed", error=str(e))
        raise EmbeddingError(f"Failed to load embedding model: {e}") from e


def unload_model() -> None:
    """Unload model to free memory."""
    global _model
    if _model is not None:
        del _model
        _model = None
        # Force garbage collection
        import gc

        gc.collect()
        logger.debug("embedding_model_unloaded")


def embed_texts(
    texts: Sequence[str],
    *,
    batch_size: int = 32,
    show_progress: bool = False,
    progress_callback: Callable[[int, int], None] | None = None,
    device: str = "auto",
) -> EmbeddingResult:
    """Generate embeddings for multiple texts.

    Args:
        texts: Texts to embed
        batch_size: Batch size for processing
        show_progress: Show progress bar
        progress_callback: Optional callback(current, total) for progress
        device: Device to run on

    Returns:
        EmbeddingResult with dense and sparse embeddings

    Raises:
        EmbeddingError: If embedding generation fails after retries
    """
    from vault_tools.models.chunk import EmbeddingResult

    if not texts:
        return EmbeddingResult(
            dense=np.array([], dtype=np.float32).reshape(0, EMBEDDING_DIM),
            sparse=[],
        )

    texts_list = list(texts)
    last_error: Exception | None = None

    for attempt in range(MAX_RETRIES):
        try:
            model = load_model(device=device)

            logger.debug(
                "generating_embeddings",
                count=len(texts_list),
                batch_size=batch_size,
                attempt=attempt + 1,
            )

            # Generate embeddings
            # BGE-M3 via sentence-transformers returns dense embeddings by default
            dense_embeddings = model.encode(
                texts_list,
                batch_size=batch_size,
                show_progress_bar=show_progress,
                convert_to_numpy=True,
                normalize_embeddings=True,  # L2 normalize for cosine similarity
            )

            # Ensure correct dtype
            dense_embeddings = np.asarray(dense_embeddings, dtype=np.float32)

            # Generate sparse embeddings (lexical weights)
            # Note: sentence-transformers doesn't directly expose BGE-M3's sparse output
            # We'll compute a simple TF-based sparse representation as fallback
            sparse_embeddings = _compute_sparse_embeddings(texts_list)

            if progress_callback:
                progress_callback(len(texts_list), len(texts_list))

            logger.debug(
                "embeddings_generated",
                count=len(texts_list),
                dense_shape=dense_embeddings.shape,
            )

            return EmbeddingResult(
                dense=dense_embeddings,
                sparse=sparse_embeddings,
            )

        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES - 1:
                logger.warning(
                    "embedding_retry",
                    attempt=attempt + 1,
                    error=str(e),
                    delay=RETRY_DELAY,
                )
                time.sleep(RETRY_DELAY)
            else:
                logger.error(
                    "embedding_failed_after_retries",
                    attempts=MAX_RETRIES,
                    error=str(e),
                )

    raise EmbeddingError(f"Embedding generation failed after {MAX_RETRIES} attempts: {last_error}")


def embed_query(
    query: str,
    *,
    device: str = "auto",
) -> EmbeddingResult:
    """Generate embedding for a search query.

    Uses query-specific encoding if available.

    Args:
        query: Query text
        device: Device to run on

    Returns:
        EmbeddingResult with dense and sparse embeddings

    Raises:
        EmbeddingError: If embedding generation fails
    """
    from vault_tools.models.chunk import EmbeddingResult

    try:
        model = load_model(device=device)

        # BGE-M3 expects queries to be prefixed for optimal results
        # However, the sentence-transformers wrapper handles this automatically
        # for retrieval tasks if the model was trained with instructions

        dense_embedding = model.encode(
            query,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )

        dense_embedding = np.asarray(dense_embedding, dtype=np.float32)

        # Ensure 2D shape (1, dim)
        if dense_embedding.ndim == 1:
            dense_embedding = dense_embedding.reshape(1, -1)

        # Compute sparse for the query
        sparse_embeddings = _compute_sparse_embeddings([query])

        logger.debug("query_embedded", query_length=len(query))

        return EmbeddingResult(
            dense=dense_embedding,
            sparse=sparse_embeddings,
        )

    except Exception as e:
        logger.error("query_embedding_failed", error=str(e))
        raise EmbeddingError(f"Query embedding failed: {e}") from e


def _compute_sparse_embeddings(texts: Sequence[str]) -> list[dict[str, float]]:
    """Compute simple sparse embeddings based on term frequency.

    This is a fallback since sentence-transformers doesn't expose
    BGE-M3's native sparse output directly. For reranking purposes,
    this provides basic lexical matching capability.

    Args:
        texts: Texts to compute sparse embeddings for

    Returns:
        List of term -> weight dictionaries
    """
    import re
    from collections import Counter

    result: list[dict[str, float]] = []

    for text in texts:
        # Simple tokenization: lowercase, split on non-alphanumeric
        tokens = re.findall(r"\b\w+\b", text.lower())

        # Count term frequency
        counts = Counter(tokens)

        # Normalize by total tokens
        total = sum(counts.values())
        weights = {term: count / total for term, count in counts.items()} if total > 0 else {}

        # Filter to top terms (limit size of sparse vector)
        if len(weights) > MAX_SPARSE_TERMS:
            sorted_items = sorted(weights.items(), key=lambda x: x[1], reverse=True)
            weights = dict(sorted_items[:MAX_SPARSE_TERMS])

        result.append(weights)

    return result


def compute_similarity(
    query_embedding: npt.NDArray[np.float32],
    doc_embeddings: npt.NDArray[np.float32],
) -> npt.NDArray[np.float32]:
    """Compute cosine similarity between query and documents.

    Args:
        query_embedding: Query embedding (1, dim) or (dim,)
        doc_embeddings: Document embeddings (n, dim)

    Returns:
        Similarity scores (n,)
    """
    # Ensure query is 1D
    if query_embedding.ndim == 2:
        query_embedding = query_embedding.squeeze(0)

    # Dot product (embeddings are already normalized)
    similarities: npt.NDArray[np.float32] = np.dot(doc_embeddings, query_embedding)

    return similarities.astype(np.float32)


def get_embedding_dim() -> int:
    """Get embedding dimension.

    Returns:
        Embedding dimension (1024 for BGE-M3)
    """
    return EMBEDDING_DIM


def get_model_info() -> dict[str, Any]:
    """Get information about the embedding model.

    Returns:
        Dictionary with model information
    """
    return {
        "name": MODEL_NAME,
        "dimension": EMBEDDING_DIM,
        "max_seq_length": MAX_SEQ_LENGTH,
        "loaded": _model is not None,
    }


def _try_daemon_embed_texts(
    settings: Settings,
    texts: Sequence[str],
    batch_size: int = 32,
) -> EmbeddingResult | None:
    """Try to embed texts via daemon.

    Args:
        settings: Application settings
        texts: Texts to embed
        batch_size: Batch size

    Returns:
        EmbeddingResult or None if daemon unavailable
    """
    if not settings.daemon.enabled:
        return None

    try:
        from vault_tools.lib.daemon_client import embed_texts_via_daemon

        return embed_texts_via_daemon(settings, list(texts), batch_size=batch_size)
    except Exception as e:
        logger.debug("daemon_embed_texts_unavailable", error=str(e))
        return None


def _try_daemon_embed_query(
    settings: Settings,
    query: str,
) -> EmbeddingResult | None:
    """Try to embed query via daemon.

    Args:
        settings: Application settings
        query: Query text

    Returns:
        EmbeddingResult or None if daemon unavailable
    """
    if not settings.daemon.enabled:
        return None

    try:
        from vault_tools.lib.daemon_client import embed_query_via_daemon

        return embed_query_via_daemon(settings, query)
    except Exception as e:
        logger.debug("daemon_embed_query_unavailable", error=str(e))
        return None


def embed_texts_with_daemon(
    texts: Sequence[str],
    settings: Settings,
    *,
    batch_size: int = 32,
    show_progress: bool = False,
    progress_callback: Callable[[int, int], None] | None = None,
) -> EmbeddingResult:
    """Generate embeddings, using daemon if available.

    Tries daemon first for faster response. Falls back to in-process
    model loading if daemon is unavailable.

    Args:
        texts: Texts to embed
        settings: Application settings
        batch_size: Batch size for processing
        show_progress: Show progress bar
        progress_callback: Optional callback for progress

    Returns:
        EmbeddingResult with dense and sparse embeddings

    Raises:
        EmbeddingError: If embedding generation fails
    """
    # Try daemon first
    result = _try_daemon_embed_texts(settings, texts, batch_size)
    if result is not None:
        logger.debug("embed_texts_via_daemon", count=len(texts))
        if progress_callback:
            progress_callback(len(texts), len(texts))
        return result

    # Fallback to in-process
    if settings.daemon.enabled:
        print(
            "Warning: Daemon unavailable, falling back to in-process embedding",
            file=sys.stderr,
        )

    return embed_texts(
        texts,
        batch_size=batch_size,
        show_progress=show_progress,
        progress_callback=progress_callback,
        device=settings.embedding.device,
    )


def embed_query_with_daemon(
    query: str,
    settings: Settings,
) -> EmbeddingResult:
    """Generate query embedding, using daemon if available.

    Args:
        query: Query text
        settings: Application settings

    Returns:
        EmbeddingResult with dense and sparse embeddings

    Raises:
        EmbeddingError: If embedding generation fails
    """
    # Try daemon first
    result = _try_daemon_embed_query(settings, query)
    if result is not None:
        logger.debug("embed_query_via_daemon")
        return result

    # Fallback to in-process
    if settings.daemon.enabled:
        print(
            "Warning: Daemon unavailable, falling back to in-process embedding",
            file=sys.stderr,
        )

    return embed_query(query, device=settings.embedding.device)
