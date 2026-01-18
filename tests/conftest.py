"""Pytest configuration and fixtures."""

import shutil
from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from vault_tools.lib.config import DaemonConfig, Settings


@pytest.fixture
def fixtures_path() -> Path:
    """Return the path to the fixtures directory."""
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def temp_socket_path(tmp_path: Path) -> Path:
    """Return a temporary socket path."""
    return tmp_path / "test_daemon.sock"


@pytest.fixture
def daemon_settings(tmp_path: Path) -> Settings:
    """Return settings with daemon configured to temp directory."""
    socket_path = tmp_path / "daemon.sock"

    # Create a mock settings with daemon config
    settings = MagicMock(spec=Settings)
    settings.daemon = DaemonConfig(
        enabled=True,
        idle_timeout=60,
        request_timeout=30,
        startup_timeout=5,
        socket_path=str(socket_path),
        log_path=str(tmp_path / "daemon.log"),
    )
    settings.embedding = MagicMock()
    settings.embedding.device = "cpu"

    return settings


@pytest.fixture
def mock_embedding_model() -> Generator[MagicMock, None, None]:
    """Mock the embedding model to avoid loading the real model in tests."""
    import numpy as np

    mock_model = MagicMock()

    def mock_encode(
        texts: list[str],
        batch_size: int = 32,
        show_progress_bar: bool = False,
        convert_to_numpy: bool = True,
        normalize_embeddings: bool = True,
    ) -> list[list[float]]:
        # Return mock embeddings
        if isinstance(texts, str):
            return np.zeros((1, 1024), dtype=np.float32)
        return np.zeros((len(texts), 1024), dtype=np.float32)

    mock_model.encode = mock_encode

    with patch("vault_tools.lib.embeddings.load_model", return_value=mock_model):
        yield mock_model


@pytest.fixture
def vault_path(tmp_path: Path, fixtures_path: Path) -> Path:
    """
    Copy the fixture vault to a temporary directory.

    Returns the path to the temporary vault.
    """
    source = fixtures_path / "vault"
    dest = tmp_path / "vault"

    if source.exists():
        shutil.copytree(source, dest)
    else:
        # Create minimal vault structure if fixtures don't exist yet
        dest.mkdir(parents=True)
        (dest / "taegliche-notizen").mkdir()
        (dest / "todos").mkdir()
        (dest / "ereignisse").mkdir()
        (dest / "geschehnisse").mkdir()

    return dest


@pytest.fixture
def sample_todo_content() -> str:
    """Return sample todo content for testing."""
    return """\
---
status: offen
prioritaet: hoch
faellig: 2026-02-28
erstellt: 2026-01-17
---

# Steuererklaerung

Notizen zur Steuererklaerung fuer 2025.

## Aufgaben

- Belege sammeln
- Formulare ausfuellen
"""


@pytest.fixture
def sample_ereignis_content() -> str:
    """Return sample event content for testing."""
    return """\
---
datum: 2026-01-20
uhrzeit: "14:30"
ort: Praxis Dr. Mueller
erstellt: 2026-01-17
---

# Zahnarzt

Kontrolluntersuchung bei Dr. Mueller.
"""


@pytest.fixture
def sample_daily_note_content() -> str:
    """Return sample daily note content for testing."""
    return """\
---
datum: 2026-01-17
wochentag: Freitag
stimmung: 4
energie: 3
gewohnheiten:
  sport: true
  lesen: false
  meditation: true
  wasser: true
---

# Freitag, 17. Januar 2026

## Morgendliche Reflexion

Guter Start in den Tag.

## Fokus fuer heute

- vault-tools implementieren

## Ereignisse

- [[ereignisse/2026-01-17-meeting]]

## Gewohnheiten

- [x] Sport
- [ ] Lesen
- [x] Meditation
- [x] Wasser

## Abendreflexion

Produktiver Tag.
"""
