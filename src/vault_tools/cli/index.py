"""CLI commands for index operations."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import click
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table

from vault_tools.lib.config import get_settings
from vault_tools.lib.exceptions import ConfigError, StorageError
from vault_tools.lib.indexer import Indexer, IndexStats
from vault_tools.lib.logging import get_logger
from vault_tools.lib.storage import Storage

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)
console = Console()


def _get_storage_and_indexer() -> tuple[Storage, Indexer]:
    """Get storage and indexer instances.

    Returns:
        Tuple of (Storage, Indexer)

    Raises:
        click.ClickException: If setup fails
    """
    try:
        settings = get_settings()
    except ConfigError as e:
        raise click.ClickException(f"Configuration error: {e}") from e

    try:
        storage = Storage(settings.database.connection_string)
        storage.connect()

        # Ensure schema exists
        if storage.get_schema_version() is None:
            storage.init_schema()

    except StorageError as e:
        raise click.ClickException(f"Database error: {e}") from e

    indexer = Indexer(storage, settings)
    return storage, indexer


@click.group()
def index() -> None:
    """Index operations (build, stats, clear)."""
    pass


@index.command("build")
@click.option("--incremental", is_flag=True, help="Only index changed files")
@click.option("--folders", help="Comma-separated list of folders to index")
@click.option("--json", "json_output", is_flag=True, help="Output as JSON")
@click.pass_context
def index_build(
    ctx: click.Context,
    incremental: bool,
    folders: str | None,
    json_output: bool,
) -> None:
    """Build or update the search index.

    Examples:
        vault-tools index build
        vault-tools index build --incremental
        vault-tools index build --folders todos,ereignisse
    """
    storage, indexer = _get_storage_and_indexer()

    try:
        # Parse folders if provided
        folder_list: list[str] | None = None
        if folders:
            folder_list = [f.strip() for f in folders.split(",")]

        if json_output:
            # Silent progress for JSON output
            stats = indexer.build_index(folders=folder_list, incremental=incremental)
            click.echo(json.dumps(stats.to_dict(), ensure_ascii=False, separators=(",", ":")))
        else:
            # Rich progress bar
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TaskProgressColumn(),
                TimeElapsedColumn(),
                console=console,
            ) as progress:
                task = progress.add_task("Indexing...", total=None)

                def update_progress(current: int, total: int, status: str) -> None:
                    progress.update(task, completed=current, total=total, description=status)

                stats = indexer.build_index(
                    folders=folder_list,
                    incremental=incremental,
                    progress_callback=update_progress,
                )

            # Print summary
            _print_build_summary(stats)

    except Exception as e:
        logger.error("index_build_error", error=str(e))
        raise click.ClickException(str(e)) from e
    finally:
        storage.close()


def _print_build_summary(stats: IndexStats) -> None:
    """Print a summary of the build operation.

    Args:
        stats: Index statistics
    """
    console.print()
    console.print("[bold green]Index build complete![/bold green]")
    console.print()

    # Summary table
    table = Table(title="Summary", show_header=False)
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="white")

    table.add_row("Documents scanned", str(stats.documents_total))
    table.add_row("Documents indexed", f"[green]{stats.documents_indexed}[/green]")
    table.add_row("Documents skipped", str(stats.documents_skipped))
    if stats.documents_failed > 0:
        table.add_row("Documents failed", f"[red]{stats.documents_failed}[/red]")
    table.add_row("Chunks created", str(stats.chunks_created))
    table.add_row("Embeddings generated", str(stats.embeddings_generated))

    console.print(table)

    # Documents by type
    if stats.documents_by_type:
        console.print()
        type_table = Table(title="Documents by Type", show_header=True)
        type_table.add_column("Type", style="cyan")
        type_table.add_column("Count", style="white", justify="right")

        for doc_type, count in sorted(stats.documents_by_type.items()):
            type_table.add_row(doc_type, str(count))

        console.print(type_table)

    # Errors
    if stats.errors:
        console.print()
        console.print("[bold red]Errors:[/bold red]")
        for error in stats.errors[:10]:  # Show max 10 errors
            console.print(f"  [red]•[/red] {error}")
        if len(stats.errors) > 10:
            console.print(f"  ... and {len(stats.errors) - 10} more errors")


@index.command("stats")
@click.option("--json", "json_output", is_flag=True, help="Output as JSON")
@click.pass_context
def index_stats(ctx: click.Context, json_output: bool) -> None:
    """Show index statistics.

    Examples:
        vault-tools index stats
        vault-tools index stats --json
    """
    storage, indexer = _get_storage_and_indexer()

    try:
        stats = indexer.get_stats()

        if json_output:
            click.echo(json.dumps(stats, ensure_ascii=False, separators=(",", ":")))
        else:
            _print_stats(stats)

    except Exception as e:
        logger.error("index_stats_error", error=str(e))
        raise click.ClickException(str(e)) from e
    finally:
        storage.close()


def _print_stats(stats: dict[str, Any]) -> None:
    """Print index statistics in a nice format.

    Args:
        stats: Statistics dictionary from storage
    """
    console.print()
    console.print("[bold]Index Statistics[/bold]")
    console.print()

    # Main stats table
    table = Table(show_header=False)
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="white")

    table.add_row("Schema version", str(stats.get("schema_version", "N/A")))
    table.add_row("Total documents", str(stats.get("documents", 0)))
    table.add_row("Total chunks", str(stats.get("chunks", 0)))
    table.add_row("Chunks with embeddings", str(stats.get("chunks_with_embeddings", 0)))

    console.print(table)

    # Documents by type
    docs_by_type = stats.get("documents_by_type", {})
    if docs_by_type:
        console.print()
        type_table = Table(title="Documents by Type", show_header=True)
        type_table.add_column("Type", style="cyan")
        type_table.add_column("Count", style="white", justify="right")

        for doc_type, count in sorted(docs_by_type.items()):
            type_table.add_row(doc_type, str(count))

        console.print(type_table)


@index.command("clear")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
@click.pass_context
def index_clear(ctx: click.Context, yes: bool) -> None:
    """Clear the search index.

    This deletes all indexed documents and chunks from the database.
    This action cannot be undone!

    Examples:
        vault-tools index clear
        vault-tools index clear --yes
    """
    storage, indexer = _get_storage_and_indexer()

    try:
        # Get current stats for confirmation
        stats = indexer.get_stats()
        doc_count = stats.get("documents", 0)
        chunk_count = stats.get("chunks", 0)

        if doc_count == 0:
            console.print("[yellow]Index is already empty.[/yellow]")
            return

        # Confirm unless --yes flag
        if not yes:
            console.print("[bold red]Warning:[/bold red] This will delete:")
            console.print(f"  • {doc_count} documents")
            console.print(f"  • {chunk_count} chunks")
            console.print()

            if not click.confirm("Are you sure you want to clear the index?"):
                console.print("[yellow]Aborted.[/yellow]")
                return

        indexer.clear_index()
        console.print("[green]Index cleared successfully.[/green]")

    except Exception as e:
        logger.error("index_clear_error", error=str(e))
        raise click.ClickException(str(e)) from e
    finally:
        storage.close()
