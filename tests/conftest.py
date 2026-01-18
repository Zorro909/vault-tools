"""Pytest configuration and fixtures."""

import shutil
from pathlib import Path

import pytest


@pytest.fixture
def fixtures_path() -> Path:
    """Return the path to the fixtures directory."""
    return Path(__file__).parent / "fixtures"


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
