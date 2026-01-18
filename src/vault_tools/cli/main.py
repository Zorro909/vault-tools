"""Main CLI entry point for vault-tools."""

from __future__ import annotations

import json
from datetime import date, datetime

import click
from rich.console import Console
from rich.table import Table
from rich.text import Text

from vault_tools import __version__
from vault_tools.cli.daemon import daemon
from vault_tools.cli.index import index
from vault_tools.cli.vault import (
    archive,
    daily,
    ereignis,
    frontmatter_cmd,
    geschehnis,
    todo,
)
from vault_tools.lib.config import get_settings
from vault_tools.lib.exceptions import ConfigError, SearchError, StorageError
from vault_tools.lib.logging import configure_logging, get_logger
from vault_tools.lib.searcher import Searcher, SearchFilters, SearchResult
from vault_tools.lib.storage import Storage
from vault_tools.models.frontmatter import TodoPrioritaet, TodoStatus

logger = get_logger(__name__)
console = Console()


@click.group()
@click.version_option(version=__version__, prog_name="vault-tools")
@click.option("-v", "--verbose", is_flag=True, help="Enable verbose output")
@click.pass_context
def cli(ctx: click.Context, verbose: bool) -> None:
    """CLI tool for Obsidian Vault automation with semantic search."""
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    configure_logging(verbose=verbose)


# Register subcommands
cli.add_command(index)
cli.add_command(daemon)
cli.add_command(todo)
cli.add_command(ereignis)
cli.add_command(geschehnis)
cli.add_command(daily)
cli.add_command(frontmatter_cmd, name="frontmatter")
cli.add_command(archive)


def _parse_date(value: str | None) -> date | None:
    """Parse a date string in YYYY-MM-DD format."""
    if value is None:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as e:
        raise click.BadParameter(f"Invalid date format: {value}. Use YYYY-MM-DD") from e


def _parse_status(value: str | None) -> TodoStatus | None:
    """Parse a status string."""
    if value is None:
        return None
    try:
        return TodoStatus(value.lower())
    except ValueError as e:
        raise click.BadParameter(f"Invalid status: {value}. Use 'offen' or 'erledigt'") from e


def _parse_priority(value: str | None) -> TodoPrioritaet | None:
    """Parse a priority string."""
    if value is None:
        return None
    try:
        return TodoPrioritaet.from_string(value)
    except ValueError as e:
        raise click.BadParameter(
            f"Invalid priority: {value}. Use 'hoch', 'mittel', or 'niedrig'"
        ) from e


def _get_storage_and_searcher() -> tuple[Storage, Searcher]:
    """Get storage and searcher instances.

    Returns:
        Tuple of (Storage, Searcher)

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

        # Check schema exists
        if storage.get_schema_version() is None:
            raise click.ClickException(
                "Index not initialized. Run 'vault-tools index build' first."
            )

    except StorageError as e:
        raise click.ClickException(f"Database error: {e}") from e

    searcher = Searcher(storage, settings=settings)
    return storage, searcher


def _print_search_results(results: list[SearchResult]) -> None:
    """Print search results in a nice Rich format."""
    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    console.print()
    console.print(f"[bold]Found {len(results)} results:[/bold]")
    console.print()

    for i, result in enumerate(results, 1):
        # Result header with score
        score_color = "green" if result.score > 0.7 else "yellow" if result.score > 0.4 else "red"
        header = Text()
        header.append(f"{i}. ", style="bold")
        header.append(result.title, style="bold cyan")
        header.append(f" [{result.doc_type}]", style="dim")
        header.append(f" ({result.score:.2%})", style=score_color)
        console.print(header)

        # Path
        console.print(f"   [dim]{result.path}[/dim]")

        # Section if available
        if result.section_heading:
            console.print(f"   [italic]Section: {result.section_heading}[/italic]")

        # Relevant frontmatter info based on type
        fm = result.frontmatter
        if result.doc_type == "todo":
            status = fm.get("status", "")
            priority = fm.get("prioritaet", "")
            due = fm.get("faellig", "")
            status_style = "green" if status == "erledigt" else "yellow"
            info_parts = []
            if status:
                info_parts.append(f"[{status_style}]{status}[/{status_style}]")
            if priority:
                info_parts.append(f"Priority: {priority}")
            if due:
                info_parts.append(f"Due: {due}")
            if info_parts:
                console.print(f"   {' | '.join(info_parts)}")
        elif result.doc_type == "ereignis":
            datum = fm.get("datum", "")
            uhrzeit = fm.get("uhrzeit", "")
            ort = fm.get("ort", "")
            info_parts = []
            if datum:
                info_parts.append(f"Date: {datum}")
            if uhrzeit:
                info_parts.append(f"Time: {uhrzeit}")
            if ort:
                info_parts.append(f"Location: {ort}")
            if info_parts:
                console.print(f"   {' | '.join(info_parts)}")
        elif result.doc_type == "taegliche-notiz":
            datum = fm.get("datum", "")
            stimmung = fm.get("stimmung", "")
            if datum:
                console.print(f"   Date: {datum}", end="")
                if stimmung:
                    console.print(f" | Mood: {stimmung}/5")
                else:
                    console.print()

        # Content preview (truncated)
        content_preview = result.content[:200].replace("\n", " ")
        if len(result.content) > 200:
            content_preview += "..."
        console.print(f"   [dim]{content_preview}[/dim]")

        console.print()


def _print_search_results_table(results: list[SearchResult]) -> None:
    """Print search results as a compact table."""
    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return

    table = Table(title=f"Search Results ({len(results)})")
    table.add_column("#", style="dim", width=3)
    table.add_column("Title", style="cyan")
    table.add_column("Type", style="dim")
    table.add_column("Score", justify="right")
    table.add_column("Path", style="dim")

    for i, result in enumerate(results, 1):
        score_color = "green" if result.score > 0.7 else "yellow" if result.score > 0.4 else "red"
        table.add_row(
            str(i),
            result.title[:40],
            result.doc_type,
            f"[{score_color}]{result.score:.1%}[/{score_color}]",
            result.path[:40],
        )

    console.print(table)


@cli.command()
@click.argument("query", required=False)
@click.option("--type", "doc_type", help="Filter by document type")
@click.option("--status", help="Filter by status (offen/erledigt)")
@click.option("--priority", help="Filter by exact priority")
@click.option("--priority-min", help="Filter by minimum priority")
@click.option("--priority-max", help="Filter by maximum priority")
@click.option("--date", "date_exact", help="Filter by exact date (YYYY-MM-DD)")
@click.option("--date-from", help="Filter by start date")
@click.option("--date-to", help="Filter by end date")
@click.option("--similar-to", help="Find documents similar to this file")
@click.option("--include-archived", is_flag=True, help="Include archived documents")
@click.option("--limit", default=5, help="Maximum number of results")
@click.option("--json", "json_output", is_flag=True, help="Output as JSON")
@click.option("--include-content", is_flag=True, help="Include content in JSON output")
@click.option("--no-rerank", is_flag=True, help="Disable reranking")
@click.pass_context
def search(
    ctx: click.Context,
    query: str | None,
    doc_type: str | None,
    status: str | None,
    priority: str | None,
    priority_min: str | None,
    priority_max: str | None,
    date_exact: str | None,
    date_from: str | None,
    date_to: str | None,
    similar_to: str | None,
    include_archived: bool,
    limit: int,
    json_output: bool,
    include_content: bool,
    no_rerank: bool,
) -> None:
    """Search the vault with semantic search.

    Examples:

        vault-tools search "Zahnarzt Termin"

        vault-tools search "wichtige Aufgaben" --type todo --status offen

        vault-tools search "Meeting" --date-from 2026-01-01 --date-to 2026-01-31

        vault-tools search --similar-to todos/projekt-planung.md
    """
    # Suppress logging for JSON output mode
    if json_output:
        configure_logging(quiet=True)

    # Validate args
    if query is None and similar_to is None:
        raise click.UsageError("Either QUERY or --similar-to is required")

    if query is not None and similar_to is not None:
        raise click.UsageError("Cannot use both QUERY and --similar-to")

    storage, searcher = _get_storage_and_searcher()

    try:
        if similar_to:
            # Similar document search
            results = searcher.search_similar(similar_to, limit=limit)
        else:
            # Build filters
            filters = SearchFilters(
                doc_type=doc_type,
                status=_parse_status(status),
                priority=_parse_priority(priority),
                priority_min=_parse_priority(priority_min),
                priority_max=_parse_priority(priority_max),
                date_exact=_parse_date(date_exact),
                date_from=_parse_date(date_from),
                date_to=_parse_date(date_to),
                include_archived=include_archived,
            )

            # Perform search
            assert query is not None  # Already validated above
            results = searcher.search(
                query,
                filters=filters,
                limit=limit,
                rerank=not no_rerank,
            )

        # Output
        if json_output:
            output = {
                "query": query or f"similar-to:{similar_to}",
                "count": len(results),
                "results": [r.to_dict(include_content=include_content) for r in results],
            }
            click.echo(json.dumps(output, ensure_ascii=False, separators=(",", ":")))
        else:
            _print_search_results(results)

    except SearchError as e:
        logger.error("search_error", error=str(e))
        raise click.ClickException(str(e)) from e
    except Exception as e:
        logger.error("search_unexpected_error", error=str(e))
        raise click.ClickException(f"Search failed: {e}") from e
    finally:
        storage.close()


@cli.command()
@click.option(
    "--date", "target_date", help="Date for the morning message (YYYY-MM-DD, today, tomorrow)"
)
@click.option(
    "--json",
    "json_output",
    is_flag=True,
    help="Output raw context as compact JSON (for AI assistants)",
)
@click.option("--sections", help="Comma-separated list of sections to include (rich mode only)")
@click.option("--output", type=click.Path(), help="Write output to file")
@click.pass_context
def morning(
    ctx: click.Context,
    target_date: str | None,
    json_output: bool,
    sections: str | None,
    output: str | None,
) -> None:
    """Generate personalized morning message or gather context for AI.

    Default (rich mode): Formatted markdown message with rotation schedule.
    JSON mode (--json): Raw context data for AI assistant consumption.
    """
    from pathlib import Path

    from vault_tools.lib.morning import (
        gather_context,
        generate_message,
        render_morning_message,
    )

    try:
        if json_output:
            # JSON mode: raw context data, compact format
            context = gather_context(target_date=target_date)
            result = context.model_dump_json()  # No indent = compact
        else:
            # Rich mode: formatted markdown
            section_list = [s.strip() for s in sections.split(",")] if sections else None
            data = generate_message(target_date=target_date, sections=section_list)
            result = render_morning_message(data)

        if output:
            Path(output).write_text(result, encoding="utf-8")
            click.echo(f"Geschrieben nach: {output}")
        else:
            click.echo(result)
    except Exception as e:
        raise click.ClickException(f"Fehler bei Morgennachricht: {e}") from e


if __name__ == "__main__":
    cli()
