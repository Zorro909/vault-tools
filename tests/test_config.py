"""Tests for the config module."""

from pathlib import Path
from textwrap import dedent

import pytest

from vault_tools.lib.config import (
    DatabaseConfig,
    EmbeddingConfig,
    IndexConfig,
    MorningConfig,
    SearchConfig,
    Settings,
    VaultConfig,
    VaultFolders,
    load_config,
)
from vault_tools.lib.exceptions import ConfigError


class TestVaultFolders:
    """Tests for VaultFolders model."""

    def test_default_folders(self) -> None:
        """Test default folder configuration."""
        folders = VaultFolders()
        assert folders.todos == "todos"
        assert folders.ereignisse == "ereignisse"
        assert folders.geschehnisse == "geschehnisse"
        assert folders.daily == "taegliche-notizen"
        assert folders.templates == "vorlagen"
        assert folders.archive == "_archiv"

    def test_custom_folders(self) -> None:
        """Test custom folder configuration."""
        folders = VaultFolders(
            todos="tasks",
            daily="daily-notes",
        )
        assert folders.todos == "tasks"
        assert folders.daily == "daily-notes"
        # Others should be defaults
        assert folders.ereignisse == "ereignisse"


class TestVaultConfig:
    """Tests for VaultConfig model."""

    def test_valid_vault_config(self, vault_path: Path) -> None:
        """Test valid vault configuration."""
        config = VaultConfig(path=vault_path)
        assert config.path == vault_path
        assert len(config.exclude) > 0

    def test_vault_path_must_exist(self, tmp_path: Path) -> None:
        """Test that vault path must exist."""
        nonexistent = tmp_path / "nonexistent"
        with pytest.raises(ValueError, match="does not exist"):
            VaultConfig(path=nonexistent)

    def test_vault_path_must_be_directory(self, tmp_path: Path) -> None:
        """Test that vault path must be a directory."""
        file_path = tmp_path / "file.txt"
        file_path.write_text("test")
        with pytest.raises(ValueError, match="not a directory"):
            VaultConfig(path=file_path)

    def test_path_expansion(self, vault_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that paths are expanded."""
        # Test with the vault_path which exists
        config = VaultConfig(path=str(vault_path))
        assert config.path == vault_path


class TestDatabaseConfig:
    """Tests for DatabaseConfig model."""

    def test_default_database_config(self) -> None:
        """Test default database configuration."""
        config = DatabaseConfig()
        assert config.host == "localhost"
        assert config.port == 5432
        assert config.database == "vault_tools"

    def test_connection_string_no_auth(self) -> None:
        """Test connection string without authentication."""
        config = DatabaseConfig(host="db.example.com", port=5433, database="mydb")
        assert config.connection_string == "postgresql://db.example.com:5433/mydb"

    def test_connection_string_with_auth(self) -> None:
        """Test connection string with authentication."""
        config = DatabaseConfig(
            host="localhost",
            port=5432,
            database="vault",
            user="admin",
            password="secret",
        )
        assert config.connection_string == "postgresql://admin:secret@localhost:5432/vault"

    def test_port_range_validation(self) -> None:
        """Test that port must be in valid range."""
        with pytest.raises(ValueError):
            DatabaseConfig(port=0)
        with pytest.raises(ValueError):
            DatabaseConfig(port=70000)


class TestEmbeddingConfig:
    """Tests for EmbeddingConfig model."""

    def test_default_embedding_config(self) -> None:
        """Test default embedding configuration."""
        config = EmbeddingConfig()
        assert config.model == "BAAI/bge-m3"
        assert config.device == "auto"
        assert config.batch_size == 32

    def test_device_validation(self) -> None:
        """Test device validation."""
        # Valid devices
        for device in ["cpu", "cuda", "mps", "auto"]:
            config = EmbeddingConfig(device=device)
            assert config.device == device.lower()

        # Invalid device
        with pytest.raises(ValueError, match="Invalid device"):
            EmbeddingConfig(device="tpu")

    def test_batch_size_validation(self) -> None:
        """Test batch size validation."""
        with pytest.raises(ValueError):
            EmbeddingConfig(batch_size=0)
        with pytest.raises(ValueError):
            EmbeddingConfig(batch_size=300)


class TestIndexConfig:
    """Tests for IndexConfig model."""

    def test_default_index_config(self) -> None:
        """Test default index configuration."""
        config = IndexConfig()
        assert config.chunk_threshold == 400

    def test_chunk_threshold_validation(self) -> None:
        """Test chunk threshold validation."""
        with pytest.raises(ValueError):
            IndexConfig(chunk_threshold=50)  # too low
        with pytest.raises(ValueError):
            IndexConfig(chunk_threshold=3000)  # too high


class TestSearchConfig:
    """Tests for SearchConfig model."""

    def test_default_search_config(self) -> None:
        """Test default search configuration."""
        config = SearchConfig()
        assert config.default_limit == 10
        assert config.min_score == 0.3
        assert config.dense_weight == 0.7
        assert config.sparse_weight == 0.3

    def test_weights_must_sum_to_one(self) -> None:
        """Test that dense and sparse weights must sum to 1.0."""
        # Valid weights
        config = SearchConfig(dense_weight=0.8, sparse_weight=0.2)
        assert config.dense_weight + config.sparse_weight == 1.0

        # Invalid weights
        with pytest.raises(ValueError, match="must equal 1.0"):
            SearchConfig(dense_weight=0.5, sparse_weight=0.3)

    def test_limit_validation(self) -> None:
        """Test limit validation."""
        with pytest.raises(ValueError):
            SearchConfig(default_limit=0)
        with pytest.raises(ValueError):
            SearchConfig(default_limit=200)


class TestMorningConfig:
    """Tests for MorningConfig model."""

    def test_default_morning_config(self) -> None:
        """Test default morning configuration."""
        config = MorningConfig()
        assert config.days_lookback == 1
        assert config.max_forgotten_todos == 3

    def test_validation(self) -> None:
        """Test morning config validation."""
        with pytest.raises(ValueError):
            MorningConfig(days_lookback=0)
        with pytest.raises(ValueError):
            MorningConfig(max_forgotten_todos=0)


class TestSettings:
    """Tests for Settings model."""

    def test_minimal_settings(self, vault_path: Path) -> None:
        """Test minimal settings with only vault path."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        assert settings.vault.path == vault_path
        # Should have defaults for other sections
        assert settings.database.host == "localhost"
        assert settings.embedding.model == "BAAI/bge-m3"
        assert settings.search.default_limit == 10

    def test_full_settings(self, vault_path: Path) -> None:
        """Test full settings configuration."""
        settings = Settings(
            vault=VaultConfig(path=vault_path),
            database=DatabaseConfig(host="db.example.com"),
            embedding=EmbeddingConfig(batch_size=64),
            search=SearchConfig(default_limit=20),
        )
        assert settings.database.host == "db.example.com"
        assert settings.embedding.batch_size == 64
        assert settings.search.default_limit == 20


class TestLoadConfig:
    """Tests for load_config function."""

    def test_load_valid_config(self, tmp_path: Path, vault_path: Path) -> None:
        """Test loading a valid config file."""
        config_file = tmp_path / "settings.yaml"
        config_file.write_text(
            dedent(f"""\
            vault:
              path: {vault_path}
              exclude:
                - .obsidian

            database:
              host: localhost
              port: 5432
              database: test_db

            search:
              default_limit: 15
              dense_weight: 0.6
              sparse_weight: 0.4
            """)
        )

        settings = load_config(config_file)
        assert settings.vault.path == vault_path
        assert settings.database.database == "test_db"
        assert settings.search.default_limit == 15

    def test_load_config_not_found(self, tmp_path: Path) -> None:
        """Test loading non-existent config."""
        nonexistent = tmp_path / "nonexistent.yaml"
        with pytest.raises(ConfigError, match="not found"):
            load_config(nonexistent)

    def test_load_invalid_yaml(self, tmp_path: Path) -> None:
        """Test loading invalid YAML."""
        config_file = tmp_path / "settings.yaml"
        config_file.write_text("invalid: yaml: content: [")
        with pytest.raises(ConfigError, match="Invalid YAML"):
            load_config(config_file)

    def test_load_config_with_env_override(
        self, tmp_path: Path, vault_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that environment variables override config."""
        config_file = tmp_path / "settings.yaml"
        config_file.write_text(
            dedent(f"""\
            vault:
              path: {vault_path}

            database:
              host: localhost
              port: 5432
              database: original_db
            """)
        )

        # Set environment variables
        monkeypatch.setenv("PGHOST", "env-host")
        monkeypatch.setenv("PGPORT", "5433")
        monkeypatch.setenv("PGDATABASE", "env_db")

        settings = load_config(config_file)
        assert settings.database.host == "env-host"
        assert settings.database.port == 5433
        assert settings.database.database == "env_db"

    def test_load_config_with_database_url(
        self, tmp_path: Path, vault_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that DATABASE_URL is parsed correctly."""
        config_file = tmp_path / "settings.yaml"
        config_file.write_text(
            dedent(f"""\
            vault:
              path: {vault_path}
            """)
        )

        monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@dbhost:5434/mydb")

        settings = load_config(config_file)
        assert settings.database.host == "dbhost"
        assert settings.database.port == 5434
        assert settings.database.database == "mydb"
        assert settings.database.user == "user"
        assert settings.database.password == "pass"

    def test_load_config_validation_error(self, tmp_path: Path, vault_path: Path) -> None:
        """Test config validation error."""
        config_file = tmp_path / "settings.yaml"
        config_file.write_text(
            dedent(f"""\
            vault:
              path: {vault_path}

            search:
              dense_weight: 0.5
              sparse_weight: 0.3
            """)
        )

        with pytest.raises(ConfigError, match="validation failed"):
            load_config(config_file)
