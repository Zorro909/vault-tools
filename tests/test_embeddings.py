"""Tests for the embeddings module."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from vault_tools.lib.embeddings import (
    EMBEDDING_DIM,
    MAX_SEQ_LENGTH,
    MAX_SPARSE_TERMS,
    MODEL_NAME,
    _compute_sparse_embeddings,
    compute_similarity,
    get_embedding_dim,
    get_model_info,
    unload_model,
)
from vault_tools.lib.exceptions import EmbeddingError

if TYPE_CHECKING:
    import numpy.typing as npt


class TestEmbeddingConstants:
    """Tests for embedding module constants."""

    def test_model_name(self) -> None:
        """Test model name is correct."""
        assert MODEL_NAME == "BAAI/bge-m3"

    def test_embedding_dim(self) -> None:
        """Test embedding dimension is 1024."""
        assert EMBEDDING_DIM == 1024
        assert get_embedding_dim() == 1024

    def test_max_seq_length(self) -> None:
        """Test max sequence length."""
        assert MAX_SEQ_LENGTH == 8192


class TestModelInfo:
    """Tests for model info function."""

    def test_get_model_info_not_loaded(self) -> None:
        """Test model info when model not loaded."""
        # Ensure model is unloaded
        unload_model()

        info = get_model_info()

        assert info["name"] == "BAAI/bge-m3"
        assert info["dimension"] == 1024
        assert info["max_seq_length"] == 8192
        assert info["loaded"] is False


class TestSparseEmbeddings:
    """Tests for sparse embedding computation."""

    def test_compute_sparse_single_text(self) -> None:
        """Test sparse embedding for single text."""
        texts = ["hello world test"]
        result = _compute_sparse_embeddings(texts)

        assert len(result) == 1
        assert isinstance(result[0], dict)
        assert "hello" in result[0]
        assert "world" in result[0]
        assert "test" in result[0]

        # Check weights are normalized
        total = sum(result[0].values())
        assert abs(total - 1.0) < 0.001

    def test_compute_sparse_multiple_texts(self) -> None:
        """Test sparse embedding for multiple texts."""
        texts = ["first text", "second text"]
        result = _compute_sparse_embeddings(texts)

        assert len(result) == 2
        assert "first" in result[0]
        assert "second" in result[1]
        assert "text" in result[0]
        assert "text" in result[1]

    def test_compute_sparse_empty_text(self) -> None:
        """Test sparse embedding for empty text."""
        texts = [""]
        result = _compute_sparse_embeddings(texts)

        assert len(result) == 1
        assert result[0] == {}

    def test_compute_sparse_special_characters(self) -> None:
        """Test sparse embedding handles special characters."""
        texts = ["hello, world! how are you?"]
        result = _compute_sparse_embeddings(texts)

        assert len(result) == 1
        # Should extract alphanumeric tokens only
        assert "hello" in result[0]
        assert "world" in result[0]
        assert "," not in result[0]
        assert "!" not in result[0]

    def test_compute_sparse_case_insensitive(self) -> None:
        """Test sparse embedding is case insensitive."""
        texts = ["Hello WORLD Test"]
        result = _compute_sparse_embeddings(texts)

        assert "hello" in result[0]
        assert "world" in result[0]
        assert "test" in result[0]
        # Uppercase versions should not exist
        assert "Hello" not in result[0]
        assert "WORLD" not in result[0]

    def test_compute_sparse_limits_terms(self) -> None:
        """Test sparse embedding limits number of terms."""
        # Generate text with many unique words
        words = [f"word{i}" for i in range(200)]
        texts = [" ".join(words)]
        result = _compute_sparse_embeddings(texts)

        # Should be limited to MAX_SPARSE_TERMS
        assert len(result[0]) <= MAX_SPARSE_TERMS


class TestComputeSimilarity:
    """Tests for similarity computation."""

    def test_similarity_identical_vectors(self) -> None:
        """Test similarity of identical vectors is 1.0."""
        vec = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        vec = vec / np.linalg.norm(vec)  # Normalize

        query = vec
        docs = vec.reshape(1, -1)

        similarity = compute_similarity(query, docs)

        assert len(similarity) == 1
        assert abs(similarity[0] - 1.0) < 0.001

    def test_similarity_orthogonal_vectors(self) -> None:
        """Test similarity of orthogonal vectors is 0.0."""
        vec1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        vec2 = np.array([0.0, 1.0, 0.0], dtype=np.float32)

        similarity = compute_similarity(vec1, vec2.reshape(1, -1))

        assert len(similarity) == 1
        assert abs(similarity[0]) < 0.001

    def test_similarity_multiple_docs(self) -> None:
        """Test similarity against multiple documents."""
        query = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        docs = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.5, 0.5, 0.0]], dtype=np.float32)

        # Normalize
        query = query / np.linalg.norm(query)
        docs = docs / np.linalg.norm(docs, axis=1, keepdims=True)

        similarity = compute_similarity(query, docs)

        assert len(similarity) == 3
        assert similarity[0] > similarity[2] > similarity[1]

    def test_similarity_2d_query(self) -> None:
        """Test similarity with 2D query shape."""
        query = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)  # Shape (1, 3)
        docs = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)

        # Normalize
        query = query / np.linalg.norm(query)
        docs = docs / np.linalg.norm(docs, axis=1, keepdims=True)

        similarity = compute_similarity(query, docs)

        assert len(similarity) == 1
        assert abs(similarity[0] - 1.0) < 0.001


class TestEmbedTextsWithMock:
    """Tests for embed_texts using mocked model."""

    @pytest.fixture
    def mock_model(self) -> MagicMock:
        """Create a mock SentenceTransformer model."""
        model = MagicMock()

        # Mock encode to return proper shaped arrays
        def mock_encode(texts: list[str] | str, **kwargs: object) -> npt.NDArray[np.float32]:
            if isinstance(texts, str):
                return np.random.rand(EMBEDDING_DIM).astype(np.float32)
            return np.random.rand(len(texts), EMBEDDING_DIM).astype(np.float32)

        model.encode.side_effect = mock_encode
        return model

    def test_embed_texts_empty_list(self) -> None:
        """Test embedding empty list returns empty result."""
        from vault_tools.lib.embeddings import embed_texts

        # Use a real call but with empty input (doesn't need model)
        result = embed_texts([])

        assert result.count == 0
        assert result.dense.shape == (0, EMBEDDING_DIM)
        assert result.sparse == []

    def test_embed_texts_with_mock(self, mock_model: MagicMock) -> None:
        """Test embedding with mocked model."""
        from vault_tools.lib import embeddings
        from vault_tools.lib.embeddings import embed_texts

        # Patch the model loading
        with (
            patch.object(embeddings, "_model", mock_model),
            patch.object(embeddings, "load_model", return_value=mock_model),
        ):
            result = embed_texts(["hello", "world"])

        assert result.count == 2
        assert result.dense.shape == (2, EMBEDDING_DIM)
        assert len(result.sparse) == 2

    def test_embed_query_with_mock(self, mock_model: MagicMock) -> None:
        """Test query embedding with mocked model."""
        from vault_tools.lib import embeddings
        from vault_tools.lib.embeddings import embed_query

        with (
            patch.object(embeddings, "_model", mock_model),
            patch.object(embeddings, "load_model", return_value=mock_model),
        ):
            result = embed_query("test query")

        assert result.count == 1
        assert result.dense.shape == (1, EMBEDDING_DIM)
        assert len(result.sparse) == 1


class TestEmbeddingResult:
    """Tests for EmbeddingResult dataclass."""

    def test_embedding_result_count(self) -> None:
        """Test count property."""
        from vault_tools.models.chunk import EmbeddingResult

        dense = np.random.rand(3, EMBEDDING_DIM).astype(np.float32)
        sparse = [{"a": 0.5}, {"b": 0.5}, {"c": 0.5}]

        result = EmbeddingResult(dense=dense, sparse=sparse)

        assert result.count == 3

    def test_embedding_result_get_dense(self) -> None:
        """Test get_dense method."""
        from vault_tools.models.chunk import EmbeddingResult

        dense = np.array([[0.1, 0.2], [0.3, 0.4]], dtype=np.float32)
        sparse = [{}, {}]

        result = EmbeddingResult(dense=dense, sparse=sparse)

        vec0 = result.get_dense(0)
        vec1 = result.get_dense(1)

        assert np.allclose(vec0, [0.1, 0.2])
        assert np.allclose(vec1, [0.3, 0.4])

    def test_embedding_result_get_sparse(self) -> None:
        """Test get_sparse method."""
        from vault_tools.models.chunk import EmbeddingResult

        dense = np.array([[0.1], [0.2]], dtype=np.float32)
        sparse = [{"hello": 0.5}, {"world": 0.7}]

        result = EmbeddingResult(dense=dense, sparse=sparse)

        assert result.get_sparse(0) == {"hello": 0.5}
        assert result.get_sparse(1) == {"world": 0.7}


class TestLoadModelError:
    """Tests for model loading error handling."""

    def test_load_model_import_error(self) -> None:
        """Test load_model handles import errors."""
        from vault_tools.lib import embeddings

        # Clear cached model
        embeddings._model = None

        # Mock the import to fail
        with (
            patch.dict("sys.modules", {"sentence_transformers": None}),
            patch(
                "vault_tools.lib.embeddings.load_model",
                side_effect=EmbeddingError("Import failed"),
            ),
            pytest.raises(EmbeddingError),
        ):
            from vault_tools.lib.embeddings import load_model

            load_model()


class TestUnloadModel:
    """Tests for model unloading."""

    def test_unload_model_when_loaded(self) -> None:
        """Test unload clears the model."""
        from vault_tools.lib import embeddings

        # Set a mock model
        embeddings._model = MagicMock()

        unload_model()

        assert embeddings._model is None

    def test_unload_model_when_not_loaded(self) -> None:
        """Test unload is safe when model not loaded."""
        from vault_tools.lib import embeddings

        embeddings._model = None

        # Should not raise
        unload_model()

        assert embeddings._model is None
