"""Main CLI entry point for vault-tools."""

import click

from vault_tools import __version__
from vault_tools.lib.logging import configure_logging


@click.group()
@click.version_option(version=__version__, prog_name="vault-tools")
@click.option("-v", "--verbose", is_flag=True, help="Enable verbose output")
@click.pass_context
def cli(ctx: click.Context, verbose: bool) -> None:
    """CLI tool for Obsidian Vault automation with semantic search."""
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    configure_logging(verbose=verbose)


@cli.group()
def index() -> None:
    """Index operations (build, stats, clear)."""
    pass


@index.command("build")
@click.option("--incremental", is_flag=True, help="Only index changed files")
@click.option("--folders", help="Comma-separated list of folders to index")
@click.pass_context
def index_build(ctx: click.Context, incremental: bool, folders: str | None) -> None:
    """Build or update the search index."""
    click.echo("Index build not yet implemented (Phase 3)")


@index.command("stats")
@click.pass_context
def index_stats(ctx: click.Context) -> None:
    """Show index statistics."""
    click.echo("Index stats not yet implemented (Phase 3)")


@index.command("clear")
@click.pass_context
def index_clear(ctx: click.Context) -> None:
    """Clear the search index."""
    click.echo("Index clear not yet implemented (Phase 3)")


@cli.command()
@click.argument("query", required=False)
@click.option("--type", "doc_type", help="Filter by document type")
@click.option("--status", help="Filter by status (offen/erledigt)")
@click.option("--priority", help="Filter by exact priority")
@click.option("--priority-min", help="Filter by minimum priority")
@click.option("--priority-max", help="Filter by maximum priority")
@click.option("--date", help="Filter by exact date (YYYY-MM-DD)")
@click.option("--date-from", help="Filter by start date")
@click.option("--date-to", help="Filter by end date")
@click.option("--similar-to", help="Find documents similar to this file")
@click.option("--include-archived", is_flag=True, help="Include archived documents")
@click.option("--limit", default=10, help="Maximum number of results")
@click.option("--json", "json_output", is_flag=True, help="Output as JSON")
@click.pass_context
def search(
    ctx: click.Context,
    query: str | None,
    doc_type: str | None,
    status: str | None,
    priority: str | None,
    priority_min: str | None,
    priority_max: str | None,
    date: str | None,
    date_from: str | None,
    date_to: str | None,
    similar_to: str | None,
    include_archived: bool,
    limit: int,
    json_output: bool,
) -> None:
    """Search the vault with semantic search."""
    click.echo("Search not yet implemented (Phase 4)")


@cli.group()
def todo() -> None:
    """Todo operations (create, list, complete, reopen, show)."""
    pass


@todo.command("create")
@click.argument("title")
@click.option("--priority", type=click.Choice(["hoch", "mittel", "niedrig"]), default="mittel")
@click.option("--due", help="Due date (YYYY-MM-DD)")
@click.pass_context
def todo_create(ctx: click.Context, title: str, priority: str, due: str | None) -> None:
    """Create a new todo."""
    click.echo("Todo create not yet implemented (Phase 5)")


@todo.command("list")
@click.option("--status", type=click.Choice(["offen", "erledigt"]))
@click.option("--json", "json_output", is_flag=True, help="Output as JSON")
@click.pass_context
def todo_list(ctx: click.Context, status: str | None, json_output: bool) -> None:
    """List todos."""
    click.echo("Todo list not yet implemented (Phase 5)")


@todo.command("complete")
@click.argument("path")
@click.pass_context
def todo_complete(ctx: click.Context, path: str) -> None:
    """Mark a todo as completed."""
    click.echo("Todo complete not yet implemented (Phase 5)")


@todo.command("reopen")
@click.argument("path")
@click.pass_context
def todo_reopen(ctx: click.Context, path: str) -> None:
    """Reopen a completed todo."""
    click.echo("Todo reopen not yet implemented (Phase 5)")


@todo.command("show")
@click.argument("path")
@click.pass_context
def todo_show(ctx: click.Context, path: str) -> None:
    """Show a todo's details."""
    click.echo("Todo show not yet implemented (Phase 5)")


@cli.group()
def ereignis() -> None:
    """Event operations (create, list, show)."""
    pass


@ereignis.command("create")
@click.argument("title")
@click.option("--date", required=True, help="Event date (YYYY-MM-DD)")
@click.option("--time", help="Event time (HH:MM)")
@click.option("--location", help="Event location")
@click.pass_context
def ereignis_create(
    ctx: click.Context, title: str, date: str, time: str | None, location: str | None
) -> None:
    """Create a new event."""
    click.echo("Ereignis create not yet implemented (Phase 5)")


@ereignis.command("list")
@click.option("--from", "from_date", help="Start date filter")
@click.option("--to", "to_date", help="End date filter")
@click.pass_context
def ereignis_list(ctx: click.Context, from_date: str | None, to_date: str | None) -> None:
    """List events."""
    click.echo("Ereignis list not yet implemented (Phase 5)")


@ereignis.command("show")
@click.argument("path")
@click.pass_context
def ereignis_show(ctx: click.Context, path: str) -> None:
    """Show an event's details."""
    click.echo("Ereignis show not yet implemented (Phase 5)")


@cli.group()
def geschehnis() -> None:
    """Past event operations (create, list, show)."""
    pass


@geschehnis.command("create")
@click.argument("title")
@click.option("--category", help="Event category")
@click.pass_context
def geschehnis_create(ctx: click.Context, title: str, category: str | None) -> None:
    """Create a new past event record."""
    click.echo("Geschehnis create not yet implemented (Phase 5)")


@geschehnis.command("list")
@click.option("--category", help="Filter by category")
@click.pass_context
def geschehnis_list(ctx: click.Context, category: str | None) -> None:
    """List past events."""
    click.echo("Geschehnis list not yet implemented (Phase 5)")


@geschehnis.command("show")
@click.argument("path")
@click.pass_context
def geschehnis_show(ctx: click.Context, path: str) -> None:
    """Show a past event's details."""
    click.echo("Geschehnis show not yet implemented (Phase 5)")


@cli.command()
@click.option("--date", help="Date for the daily note (YYYY-MM-DD)")
@click.pass_context
def daily(ctx: click.Context, date: str | None) -> None:
    """Create or open a daily note."""
    click.echo("Daily not yet implemented (Phase 5)")


@cli.group()
def frontmatter() -> None:
    """Frontmatter operations (get, set, show)."""
    pass


@frontmatter.command("get")
@click.argument("path")
@click.argument("key")
@click.pass_context
def frontmatter_get(ctx: click.Context, path: str, key: str) -> None:
    """Get a frontmatter value."""
    click.echo("Frontmatter get not yet implemented (Phase 5)")


@frontmatter.command("set")
@click.argument("path")
@click.argument("key_value")  # format: key=value
@click.pass_context
def frontmatter_set(ctx: click.Context, path: str, key_value: str) -> None:
    """Set a frontmatter value."""
    click.echo("Frontmatter set not yet implemented (Phase 5)")


@frontmatter.command("show")
@click.argument("path")
@click.pass_context
def frontmatter_show(ctx: click.Context, path: str) -> None:
    """Show all frontmatter for a file."""
    click.echo("Frontmatter show not yet implemented (Phase 5)")


@cli.command()
@click.argument("path")
@click.pass_context
def archive(ctx: click.Context, path: str) -> None:
    """Archive a file to _archiv/."""
    click.echo("Archive not yet implemented (Phase 5)")


@cli.command()
@click.option("--date", help="Date for the morning message (YYYY-MM-DD)")
@click.option("--json", "json_output", is_flag=True, help="Output as JSON")
@click.option("--sections", help="Comma-separated list of sections to include")
@click.option("--output", type=click.Path(), help="Write output to file")
@click.pass_context
def morning(
    ctx: click.Context,
    date: str | None,
    json_output: bool,
    sections: str | None,
    output: str | None,
) -> None:
    """Generate the personalized morning message."""
    click.echo("Morning not yet implemented (Phase 6)")


if __name__ == "__main__":
    cli()
