# vault-tools development commands
# Run `just --list` to see all available commands

# Default recipe: show help
default:
    @just --list

# === Setup ===

# Install all dependencies (including dev)
dev-install:
    uv sync --all-extras

# Install production dependencies only
install:
    uv sync

# Update dependencies to latest versions
update:
    uv lock --upgrade
    uv sync --all-extras

# === Verification ===

# Run all checks (format, lint, typecheck, test with coverage)
# No feature is complete without `just check` passing
check: format-check lint typecheck test-cov

# Run linter
lint:
    uv run ruff check src/ tests/

# Run linter with auto-fix
lint-fix:
    uv run ruff check --fix src/ tests/

# Run formatter check
format-check:
    uv run ruff format --check src/ tests/

# Run formatter
format:
    uv run ruff format src/ tests/

# Run type checker
typecheck:
    uv run mypy src/

# Run tests
test *ARGS:
    uv run pytest {{ARGS}}

# Run tests with coverage
test-cov:
    uv run pytest --cov=src/vault_tools --cov-report=term-missing --cov-report=html

# Run tests matching a pattern
test-k PATTERN:
    uv run pytest -k "{{PATTERN}}"

# === Development ===

# Run vault-tools CLI
run *ARGS:
    uv run vault-tools {{ARGS}}

# Run vault-tools with verbose output
run-v *ARGS:
    uv run vault-tools -v {{ARGS}}

# Show CLI help
help:
    uv run vault-tools --help

# === Build ===

# Build the package
build:
    uv build

# Clean build artifacts
clean:
    rm -rf dist/ build/ *.egg-info .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage

# === Git ===

# Pre-commit check (run before committing)
pre-commit: format lint typecheck test

# Show git status
status:
    git status

# === Database ===

# Check if PostgreSQL is running
db-check:
    @pg_isready -h localhost -p 5432 && echo "PostgreSQL is running" || echo "PostgreSQL is not running"

# === Quick shortcuts ===

# Alias for check
c: check

# Alias for test
t *ARGS: (test ARGS)

# Alias for lint-fix + format
fix: lint-fix format
