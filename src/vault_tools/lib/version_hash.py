"""Code versioning via SHA256 hash of source files."""

from __future__ import annotations

import hashlib
import importlib.util
from functools import lru_cache
from pathlib import Path


def _get_package_path() -> Path:
    """Get the path to the vault_tools package.

    Returns:
        Path to the package directory

    Raises:
        RuntimeError: If package cannot be located
    """
    spec = importlib.util.find_spec("vault_tools")
    if spec is None:
        raise RuntimeError("Cannot locate vault_tools package")

    # Handle editable installs where origin might be __init__.py
    if spec.origin:
        return Path(spec.origin).parent

    # Fallback for namespace packages or editable installs
    if spec.submodule_search_locations:
        return Path(spec.submodule_search_locations[0])

    raise RuntimeError("Cannot determine vault_tools package path")


def compute_code_hash() -> str:
    """Compute SHA256 hash of all Python files in the vault_tools package.

    This provides a version fingerprint that changes whenever code changes,
    used by the embedding daemon to detect when it needs to restart.

    Returns:
        Hex-encoded SHA256 hash of all .py files sorted by path
    """
    package_path = _get_package_path()
    hasher = hashlib.sha256()

    # Collect all Python files, sorted for determinism
    py_files = sorted(package_path.rglob("*.py"))

    for py_file in py_files:
        # Include relative path in hash to detect file moves
        rel_path = py_file.relative_to(package_path)
        hasher.update(str(rel_path).encode("utf-8"))

        # Include file contents
        try:
            hasher.update(py_file.read_bytes())
        except OSError:
            # Skip unreadable files
            continue

    return hasher.hexdigest()


@lru_cache(maxsize=1)
def get_code_version() -> str:
    """Get cached code version hash.

    The hash is computed once and cached for the lifetime of the process.

    Returns:
        Hex-encoded SHA256 hash
    """
    return compute_code_hash()


def clear_version_cache() -> None:
    """Clear the cached version hash.

    Use this after code changes during testing.
    """
    get_code_version.cache_clear()
