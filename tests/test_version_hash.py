"""Tests for version hash module."""

from vault_tools.lib.version_hash import (
    clear_version_cache,
    compute_code_hash,
    get_code_version,
)


class TestComputeCodeHash:
    """Tests for compute_code_hash function."""

    def test_returns_hex_string(self) -> None:
        """Hash should be a valid hex string."""
        hash_value = compute_code_hash()
        assert isinstance(hash_value, str)
        assert len(hash_value) == 64  # SHA256 hex length
        assert all(c in "0123456789abcdef" for c in hash_value)

    def test_is_deterministic(self) -> None:
        """Same code should produce same hash."""
        hash1 = compute_code_hash()
        hash2 = compute_code_hash()
        assert hash1 == hash2


class TestGetCodeVersion:
    """Tests for get_code_version function."""

    def test_returns_hash(self) -> None:
        """Should return a valid hash."""
        version = get_code_version()
        assert isinstance(version, str)
        assert len(version) == 64

    def test_caching(self) -> None:
        """Should cache the result."""
        clear_version_cache()
        version1 = get_code_version()
        version2 = get_code_version()
        assert version1 == version2

    def test_matches_compute(self) -> None:
        """Cached version should match direct computation."""
        clear_version_cache()
        version = get_code_version()
        computed = compute_code_hash()
        assert version == computed


class TestClearVersionCache:
    """Tests for clear_version_cache function."""

    def test_clear_cache(self) -> None:
        """Should be able to clear cache without error."""
        get_code_version()  # Populate cache
        clear_version_cache()
        # Should be able to call again
        version = get_code_version()
        assert isinstance(version, str)
