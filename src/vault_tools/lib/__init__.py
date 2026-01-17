"""Library modules for vault-tools."""

from vault_tools.lib.config import (
    Settings,
    VaultConfig,
    DatabaseConfig,
    EmbeddingConfig,
    IndexConfig,
    SearchConfig,
    MorningConfig,
    load_config,
    get_settings,
    reload_settings,
)
from vault_tools.lib.exceptions import (
    VaultToolsError,
    ParseError,
    ValidationError,
    EmbeddingError,
    StorageError,
    ConfigError,
    DocumentNotFoundError,
    IndexError,
)
from vault_tools.lib.logging import configure_logging, get_logger
from vault_tools.lib.parser import (
    parse_file,
    extract_frontmatter,
    extract_body,
    extract_links,
    extract_sections,
    remove_dataview,
    count_tokens,
    repair_frontmatter,
    validate_and_repair_file,
)
from vault_tools.lib.storage import (
    Storage,
    create_storage,
    SCHEMA_VERSION,
)
from vault_tools.lib.embeddings import (
    load_model,
    unload_model,
    embed_texts,
    embed_query,
    compute_similarity,
    get_embedding_dim,
    get_model_info,
)

__all__ = [
    # Config
    "Settings",
    "VaultConfig",
    "DatabaseConfig",
    "EmbeddingConfig",
    "IndexConfig",
    "SearchConfig",
    "MorningConfig",
    "load_config",
    "get_settings",
    "reload_settings",
    # Exceptions
    "VaultToolsError",
    "ParseError",
    "ValidationError",
    "EmbeddingError",
    "StorageError",
    "ConfigError",
    "DocumentNotFoundError",
    "IndexError",
    # Logging
    "configure_logging",
    "get_logger",
    # Parser
    "parse_file",
    "extract_frontmatter",
    "extract_body",
    "extract_links",
    "extract_sections",
    "remove_dataview",
    "count_tokens",
    "repair_frontmatter",
    "validate_and_repair_file",
    # Storage
    "Storage",
    "create_storage",
    "SCHEMA_VERSION",
    # Embeddings
    "load_model",
    "unload_model",
    "embed_texts",
    "embed_query",
    "compute_similarity",
    "get_embedding_dim",
    "get_model_info",
]
