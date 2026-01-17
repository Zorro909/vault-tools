"""Tests for the CLI entry point."""

from click.testing import CliRunner

from vault_tools.cli.main import cli


def test_cli_help() -> None:
    """Test that --help works."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "CLI tool for Obsidian Vault automation" in result.output


def test_cli_version() -> None:
    """Test that --version works."""
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "vault-tools" in result.output
    assert "0.1.0" in result.output


def test_cli_verbose_flag() -> None:
    """Test that -v/--verbose flag is accepted."""
    runner = CliRunner()
    result = runner.invoke(cli, ["-v", "--help"])
    assert result.exit_code == 0


def test_index_subcommand() -> None:
    """Test that index subcommand exists."""
    runner = CliRunner()
    result = runner.invoke(cli, ["index", "--help"])
    assert result.exit_code == 0
    assert "build" in result.output
    assert "stats" in result.output
    assert "clear" in result.output


def test_search_subcommand() -> None:
    """Test that search subcommand exists."""
    runner = CliRunner()
    result = runner.invoke(cli, ["search", "--help"])
    assert result.exit_code == 0
    assert "--type" in result.output
    assert "--status" in result.output


def test_todo_subcommand() -> None:
    """Test that todo subcommand exists."""
    runner = CliRunner()
    result = runner.invoke(cli, ["todo", "--help"])
    assert result.exit_code == 0
    assert "create" in result.output
    assert "list" in result.output
    assert "complete" in result.output


def test_ereignis_subcommand() -> None:
    """Test that ereignis subcommand exists."""
    runner = CliRunner()
    result = runner.invoke(cli, ["ereignis", "--help"])
    assert result.exit_code == 0
    assert "create" in result.output
    assert "list" in result.output


def test_geschehnis_subcommand() -> None:
    """Test that geschehnis subcommand exists."""
    runner = CliRunner()
    result = runner.invoke(cli, ["geschehnis", "--help"])
    assert result.exit_code == 0
    assert "create" in result.output
    assert "list" in result.output


def test_morning_subcommand() -> None:
    """Test that morning subcommand exists."""
    runner = CliRunner()
    result = runner.invoke(cli, ["morning", "--help"])
    assert result.exit_code == 0
    assert "--date" in result.output
    assert "--json" in result.output
