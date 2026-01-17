# CLAUDE.md

CLI-Tool fuer Obsidian Daily Notes Vault: Semantische Suche (BGE-M3 + pgvector), CRUD-Operationen, Morgennachricht-Generator.

**Vault:** `~/git/daily-notes` | **Sprache:** Docs Deutsch, Code Englisch

## Entwicklung

**WICHTIG:** `just` Commands bevorzugen! `uv run` nur wenn kein passender `just` Shortcut existiert.

```bash
# Hauptbefehle
just check              # MUSS vor jedem Commit passieren (format, lint, typecheck, test-cov)
just test               # Tests ausfuehren
just test -v            # Tests mit verbose Output
just test-cov           # Tests mit Coverage
just typecheck          # mypy ausfuehren
just format             # Code formatieren
just lint-fix           # Linting-Fehler automatisch beheben
just fix                # lint-fix + format kombiniert

# Shortcuts
just c                  # Alias fuer check
just t                  # Alias fuer test

# CLI ausfuehren
just run --help         # vault-tools Help
just run-v <cmd>        # vault-tools mit verbose Output
```

**Vollstaendige Liste:** `just --list`

## Datenbank-Setup

```bash
# PostgreSQL + pgvector installieren
sudo dnf install postgresql-server postgresql-contrib
sudo postgresql-setup --initdb
sudo systemctl enable --now postgresql

# Datenbank erstellen
sudo -u postgres psql <<EOF
CREATE DATABASE vault_tools;
CREATE USER vault_user WITH PASSWORD 'DEIN_PASSWORT';
GRANT ALL PRIVILEGES ON DATABASE vault_tools TO vault_user;
\c vault_tools
CREATE EXTENSION vector;
EOF

# .env konfigurieren (NIE committen!)
cp .env.example .env
# DATABASE_URL=postgresql://vault_user:DEIN_PASSWORT@localhost:5432/vault_tools
```

**Hinweis:** BGE-M3 Modell ist ~2GB und wird beim ersten Start heruntergeladen.

## Architektur

```
src/vault_tools/
├── cli/           # Click CLI (main.py = Entry-point)
├── lib/           # Business-Logik (config, parser, embeddings, storage)
└── models/        # Pydantic-Modelle (document, chunk, frontmatter)
```

## Frontmatter-Schemas

| Typ | Felder |
|-----|--------|
| Todo | `status: offen\|erledigt`, `prioritaet: hoch\|mittel\|niedrig`, `faellig`, `erstellt` |
| Ereignis | `datum`, `uhrzeit`, `ort`, `erstellt` |
| Geschehnis | `datum`, `kategorie` |
| DailyNote | `datum`, `wochentag`, `stimmung: 1-5`, `energie: 1-5`, `gewohnheiten: {sport, lesen, meditation, wasser}` |

**Auto-Repair:** Parser normalisiert `15.01.2026`→`2026-01-15`, `done`→`erledigt`, `high`→`hoch`

## Konventionen

- **Dateinamen:** Kleinbuchstaben, Bindestriche, keine Umlaute (ae/oe/ue)
- **Type Hints:** mypy strict, `from __future__ import annotations`
- **Exceptions:** Alle erben von `VaultToolsError` (ParseError, ValidationError, ConfigError, StorageError, EmbeddingError)

## Dokumentation

- [SPEC.md](docs/SPEC.md) - Vollstaendige Spezifikation
