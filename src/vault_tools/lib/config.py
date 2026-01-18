"""Configuration management with Pydantic validation."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote_plus

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from vault_tools.lib.exceptions import ConfigError


class VaultFolders(BaseModel):
    """Configuration for vault folder names."""

    todos: str = "todos"
    ereignisse: str = "ereignisse"
    geschehnisse: str = "geschehnisse"
    daily: str = "taegliche-notizen"
    templates: str = "vorlagen"
    archive: str = "_archiv"

    model_config = ConfigDict(extra="forbid")


class VaultConfig(BaseModel):
    """Configuration for the Obsidian vault."""

    path: Path
    folders: VaultFolders = Field(default_factory=VaultFolders)
    exclude: list[str] = Field(
        default_factory=lambda: ["uebersichten", "vorlagen", ".obsidian", "_archiv"]
    )

    model_config = ConfigDict(extra="forbid")

    @field_validator("path", mode="before")
    @classmethod
    def expand_path(cls, v: str | Path) -> Path:
        """Expand environment variables and ~ in path."""
        if isinstance(v, str):
            v = os.path.expanduser(os.path.expandvars(v))
        return Path(v)

    @field_validator("path", mode="after")
    @classmethod
    def path_must_exist(cls, v: Path) -> Path:
        """Validate that vault path exists."""
        if not v.exists():
            raise ValueError(f"Vault path does not exist: {v}")
        if not v.is_dir():
            raise ValueError(f"Vault path is not a directory: {v}")
        return v


class DatabaseConfig(BaseModel):
    """Configuration for PostgreSQL database connection."""

    host: str = "localhost"
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = "vault_tools"
    user: str | None = None
    password: str | None = None

    model_config = ConfigDict(extra="forbid")

    @property
    def connection_string(self) -> str:
        """Generate PostgreSQL connection string."""
        user_part = ""
        if self.user:
            user_part = quote_plus(self.user)
            if self.password:
                user_part += f":{quote_plus(self.password)}"
            user_part += "@"
        return f"postgresql://{user_part}{self.host}:{self.port}/{self.database}"


class EmbeddingConfig(BaseModel):
    """Configuration for embedding model."""

    model: str = "BAAI/bge-m3"
    device: str = "auto"  # cpu | cuda | mps | auto
    batch_size: Annotated[int, Field(ge=1, le=256)] = 32

    model_config = ConfigDict(extra="forbid")

    @field_validator("device")
    @classmethod
    def validate_device(cls, v: str) -> str:
        """Validate device setting."""
        valid_devices = {"cpu", "cuda", "mps", "auto"}
        if v.lower() not in valid_devices:
            raise ValueError(f"Invalid device: {v}. Must be one of {valid_devices}")
        return v.lower()


class IndexConfig(BaseModel):
    """Configuration for indexing."""

    chunk_threshold: Annotated[int, Field(ge=100, le=2000)] = 400

    model_config = ConfigDict(extra="forbid")


class SearchConfig(BaseModel):
    """Configuration for search behavior."""

    default_limit: Annotated[int, Field(ge=1, le=100)] = 10
    min_score: Annotated[float, Field(ge=0.0, le=1.0)] = 0.3
    rerank_top_k: Annotated[int, Field(ge=1, le=500)] = 50
    dense_weight: Annotated[float, Field(ge=0.0, le=1.0)] = 0.7
    sparse_weight: Annotated[float, Field(ge=0.0, le=1.0)] = 0.3

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def weights_must_sum_to_one(self) -> SearchConfig:
        """Validate that dense and sparse weights sum to 1.0."""
        total = self.dense_weight + self.sparse_weight
        if abs(total - 1.0) > 0.01:
            raise ValueError(f"dense_weight + sparse_weight must equal 1.0, got {total}")
        return self


class MorningConfig(BaseModel):
    """Configuration for morning message generation."""

    days_lookback: Annotated[int, Field(ge=1, le=30)] = 1
    max_forgotten_todos: Annotated[int, Field(ge=1, le=10)] = 3

    model_config = ConfigDict(extra="forbid")


class DaemonConfig(BaseModel):
    """Configuration for the embedding daemon."""

    enabled: bool = True
    idle_timeout: Annotated[int, Field(ge=60, le=7200)] = 1800  # 30 minutes
    request_timeout: Annotated[int, Field(ge=10, le=600)] = 300  # 5 minutes
    startup_timeout: Annotated[int, Field(ge=5, le=120)] = 30
    socket_path: str | None = None  # Auto-generated if None
    log_path: str | None = None  # Auto-generated if None

    model_config = ConfigDict(extra="forbid")


class Settings(BaseModel):
    """Main settings container."""

    vault: VaultConfig
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    index: IndexConfig = Field(default_factory=IndexConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    morning: MorningConfig = Field(default_factory=MorningConfig)
    daemon: DaemonConfig = Field(default_factory=DaemonConfig)

    model_config = ConfigDict(extra="forbid")


class EnvSettings(BaseSettings):
    """Environment variable settings (supplements YAML config)."""

    database_url: str | None = None
    pghost: str | None = None
    pgport: int | None = None
    pgdatabase: str | None = None
    pguser: str | None = None
    pgpassword: str | None = None

    model_config = SettingsConfigDict(
        env_prefix="",
        case_sensitive=False,
    )


def _merge_env_into_config(config: dict[str, Any], env: EnvSettings) -> dict[str, Any]:
    """Merge environment variables into config dict."""
    # Ensure database section exists
    if "database" not in config:
        config["database"] = {}

    db_config = config["database"]

    # Override with environment variables
    if env.database_url:
        # Parse DATABASE_URL and override settings
        # Format: postgresql://user:pass@host:port/database
        import re

        match = re.match(
            r"postgresql://(?:([^:]+)(?::([^@]+))?@)?([^:]+):(\d+)/(.+)",
            env.database_url,
        )
        if match:
            user, password, host, port, database = match.groups()
            if user:
                db_config["user"] = user
            if password:
                db_config["password"] = password
            db_config["host"] = host
            db_config["port"] = int(port)
            db_config["database"] = database

    # Individual env vars override DATABASE_URL
    if env.pghost:
        db_config["host"] = env.pghost
    if env.pgport:
        db_config["port"] = env.pgport
    if env.pgdatabase:
        db_config["database"] = env.pgdatabase
    if env.pguser:
        db_config["user"] = env.pguser
    if env.pgpassword:
        db_config["password"] = env.pgpassword

    return config


def load_config(
    config_path: Path | None = None,
    validate_vault: bool = True,
) -> Settings:
    """
    Load configuration from YAML file and environment.

    Args:
        config_path: Path to settings.yaml. If None, looks in default locations.
        validate_vault: If False, skip vault path validation (useful for testing).

    Returns:
        Validated Settings object

    Raises:
        ConfigError: If configuration is invalid or cannot be loaded
    """
    # Find config file
    if config_path is None:
        # Look in common locations
        candidates = [
            Path("config/settings.yaml"),
            Path("settings.yaml"),
            Path.home() / ".config" / "vault-tools" / "settings.yaml",
        ]
        for candidate in candidates:
            if candidate.exists():
                config_path = candidate
                break

    if config_path is None or not config_path.exists():
        raise ConfigError(
            f"Configuration file not found. Tried: {candidates if config_path is None else config_path}"
        )

    # Load YAML config
    try:
        with open(config_path) as f:
            config_data = yaml.safe_load(f) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in {config_path}: {e}") from e
    except Exception as e:
        raise ConfigError(f"Failed to read {config_path}: {e}") from e

    # Load environment settings
    env_settings = EnvSettings()

    # Merge environment into config
    config_data = _merge_env_into_config(config_data, env_settings)

    # Handle vault path validation skip (for testing)
    if not validate_vault and "vault" in config_data and "path" in config_data["vault"]:
        vault_path = Path(config_data["vault"]["path"])
        if not vault_path.exists():
            # Create a temporary class without validation - attempt to validate
            # without path existence check
            try:
                return Settings.model_validate(config_data)
            except Exception:
                pass

    # Validate and return
    try:
        return Settings.model_validate(config_data)
    except Exception as e:
        raise ConfigError(f"Configuration validation failed: {e}") from e


@lru_cache(maxsize=1)
def get_settings(config_path: Path | None = None) -> Settings:
    """
    Get cached settings instance.

    This is the main entry point for accessing configuration.
    Settings are loaded once and cached.

    Args:
        config_path: Optional path to config file

    Returns:
        Validated Settings object
    """
    return load_config(config_path)


def reload_settings(config_path: Path | None = None) -> Settings:
    """
    Reload settings, clearing the cache.

    Use this if the config file has changed.

    Args:
        config_path: Optional path to config file

    Returns:
        Fresh validated Settings object
    """
    get_settings.cache_clear()
    return get_settings(config_path)
