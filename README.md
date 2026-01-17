# vault-tools

CLI tool for Obsidian Vault automation with semantic search (BGE-M3 + pgvector), CRUD operations, and morning message generator.

## Features

- **Semantic Search**: Find documents by meaning using BGE-M3 embeddings and pgvector
- **Vault Operations**: Create, list, complete, and archive todos, events, and notes
- **Morning Message**: Personalized daily briefing based on your vault data
- **Hybrid Retrieval**: Combines dense and sparse embeddings for better search results

## Requirements

- Python 3.14+
- PostgreSQL 15+ with pgvector extension
- Obsidian vault with German daily notes structure

## PostgreSQL + pgvector Setup

### Fedora/RHEL

```bash
# Install PostgreSQL
sudo dnf install postgresql-server postgresql-contrib

# Initialize and start
sudo postgresql-setup --initdb
sudo systemctl enable --now postgresql

# Install pgvector (Fedora 39+)
sudo dnf install pgvector

# Or build from source if not available:
# git clone https://github.com/pgvector/pgvector.git
# cd pgvector && make && sudo make install
```

### Ubuntu/Debian

```bash
# Install PostgreSQL
sudo apt install postgresql postgresql-contrib

# Install pgvector
sudo apt install postgresql-15-pgvector

# Or via PGDG repo for latest version:
# sudo apt install -y postgresql-common
# sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh
# sudo apt install postgresql-16-pgvector
```

### macOS

```bash
brew install postgresql@16 pgvector
brew services start postgresql@16
```

### Create Database

```bash
# Connect as postgres user
sudo -u postgres psql

# In psql:
CREATE DATABASE vault_tools;
CREATE USER vault_user WITH PASSWORD 'your_secure_password';
GRANT ALL PRIVILEGES ON DATABASE vault_tools TO vault_user;
\c vault_tools
CREATE EXTENSION vector;
GRANT ALL ON SCHEMA public TO vault_user;
\q
```

## Installation

```bash
# Clone repository
git clone https://github.com/Zorro909/vault-tools.git
cd vault-tools

# Install with uv
uv sync

# Copy and configure environment
cp .env.example .env
# Edit .env with your database credentials

# Verify installation
uv run vault-tools --help
```

## Quick Start

```bash
# Build the search index
vault-tools index build

# Search your vault
vault-tools search "Wann war der Zahnarzt?"

# Create a todo
vault-tools todo create "Steuererklaerung" --priority hoch --due 2026-02-28

# Generate morning message
vault-tools morning
```

## Commands

### Index

```bash
vault-tools index build              # Full index
vault-tools index build --incremental # Update only changed files
vault-tools index stats              # Show statistics
vault-tools index clear              # Clear index
```

### Search

```bash
vault-tools search "query"
vault-tools search "query" --type todo --status offen
vault-tools search --similar-to path/to/file.md
vault-tools search "query" --json
```

### Vault Operations

```bash
# Todos
vault-tools todo create "Title" --priority hoch
vault-tools todo list --status offen
vault-tools todo complete path/to/todo.md

# Events
vault-tools ereignis create "Title" --date 2026-01-20 --time 14:30
vault-tools ereignis list --from today --to +7d

# Daily notes
vault-tools daily              # Today
vault-tools daily --date 2026-01-15
```

### Morning Message

```bash
vault-tools morning
vault-tools morning --date 2026-01-20
vault-tools morning --json
vault-tools morning --sections greeting,events,overdue
```

## Configuration

Configuration is loaded from `config/settings.yaml` and environment variables.

See `.env.example` for environment variable options.

## Development

```bash
# Install dev dependencies
uv sync --all-extras

# Run tests
uv run pytest

# Type checking
uv run mypy src/

# Linting
uv run ruff check src/
```

## License

MIT
