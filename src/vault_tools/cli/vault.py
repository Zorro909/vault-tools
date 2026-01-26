"""CLI commands for vault operations (CRUD)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import click
from rich.console import Console
from rich.table import Table

from vault_tools.lib.config import get_settings
from vault_tools.lib.exceptions import DocumentNotFoundError, ValidationError
from vault_tools.lib.logging import get_logger
from vault_tools.lib.vault_ops import (
    archive_file,
    complete_todo,
    create_ereignis,
    create_geschehnis,
    create_todo,
    get_frontmatter,
    get_or_create_daily_note,
    list_ereignisse,
    list_geschehnisse,
    list_todos,
    parse_relative_date,
    parse_time_strict,
    reopen_todo,
    update_frontmatter,
)
from vault_tools.models.frontmatter import TodoPrioritaet, TodoStatus

logger = get_logger(__name__)
console = Console()
console_err = Console(stderr=True)


# =============================================================================
# Helper Functions
# =============================================================================


def _print_error(message: str) -> None:
    """Print error message in red."""
    console_err.print(f"[red]Fehler:[/red] {message}")


def _print_warning(message: str) -> None:
    """Print warning message in yellow."""
    console_err.print(f"[yellow]Warnung:[/yellow] {message}")


def _print_success(message: str) -> None:
    """Print success message in green."""
    console.print(f"[green]✓[/green] {message}")


def _format_pagination_footer(page: int, limit: int, total: int) -> str:
    """Format pagination footer message."""
    total_pages = math.ceil(total / limit) if limit > 0 else 1
    start = (page - 1) * limit + 1
    end = min(page * limit, total)

    footer = f"Seite {page} von {total_pages} ({total} Ergebnisse"
    if total > 0:
        footer += f", zeige {start}-{end}"
    footer += ")"

    if page < total_pages:
        footer += f" - naechste: --page {page + 1}"

    return footer


def _output_json(data: dict[str, Any]) -> None:
    """Output data as JSON."""
    click.echo(json.dumps(data, ensure_ascii=False, default=str, separators=(",", ":")))


def _resolve_path(path: str) -> Path:
    """Resolve a path relative to vault root."""
    settings = get_settings()
    path_obj = Path(path)

    if path_obj.is_absolute():
        return path_obj

    return settings.vault.path / path


# =============================================================================
# Todo Commands
# =============================================================================


@click.group()
def todo() -> None:
    """Todo-Operationen: erstellen, auflisten, abschliessen."""


@todo.command("create")
@click.argument("title")
@click.option(
    "--priority",
    "-p",
    type=click.Choice(["hoch", "mittel", "niedrig"]),
    default="mittel",
    help="Prioritaet (default: mittel)",
)
@click.option(
    "--due",
    "-d",
    "due_date",
    help="Faelligkeitsdatum (YYYY-MM-DD, today, +7d, etc.)",
)
@click.option(
    "--body",
    "-b",
    help="Inhalt/Beschreibung des Todos",
)
def todo_create(title: str, priority: str, due_date: str | None, body: str | None) -> None:
    """Erstellt neues Todo."""
    try:
        faellig = None
        if due_date:
            faellig = parse_relative_date(due_date)

        path = create_todo(title=title, prioritaet=priority, faellig=faellig, body=body)
        settings = get_settings()
        rel_path = path.relative_to(settings.vault.path)
        _print_success(f"Todo erstellt: {rel_path}")

    except ValueError as e:
        _print_error(str(e))
        raise SystemExit(1) from e
    except Exception as e:
        _print_error(f"Todo konnte nicht erstellt werden: {e}")
        raise SystemExit(1) from e


@todo.command("list")
@click.option(
    "--status",
    "-s",
    type=click.Choice(["offen", "erledigt"]),
    help="Nach Status filtern",
)
@click.option(
    "--priority",
    "-p",
    type=click.Choice(["hoch", "mittel", "niedrig"]),
    help="Nach Prioritaet filtern",
)
@click.option("--limit", "-l", default=10, help="Max Ergebnisse (default: 10)")
@click.option("--all", "show_all", is_flag=True, help="Alle Ergebnisse anzeigen")
@click.option("--page", default=1, help="Seite fuer Pagination")
@click.option("--include-archived", is_flag=True, help="Archivierte einschliessen")
@click.option("--json", "as_json", is_flag=True, help="JSON-Ausgabe")
def todo_list(
    status: str | None,
    priority: str | None,
    limit: int,
    show_all: bool,
    page: int,
    include_archived: bool,
    as_json: bool,
) -> None:
    """Listet Todos."""
    try:
        # Convert strings to enums
        status_enum = TodoStatus(status) if status else None
        priority_enum = TodoPrioritaet(priority) if priority else None

        # Calculate pagination
        effective_limit = 10000 if show_all else limit
        offset = (page - 1) * effective_limit

        documents, total = list_todos(
            status=status_enum,
            prioritaet=priority_enum,
            include_archived=include_archived,
            limit=effective_limit,
            offset=offset,
        )

        if as_json:
            items = []
            for doc in documents:
                items.append(
                    {
                        "title": doc.title,
                        "path": str(doc.path),
                        "status": doc.frontmatter_raw.get("status"),
                        "prioritaet": doc.frontmatter_raw.get("prioritaet"),
                        "faellig": doc.frontmatter_raw.get("faellig"),
                    }
                )
            _output_json(
                {
                    "items": items,
                    "total": total,
                    "page": page,
                    "limit": effective_limit,
                }
            )
            return

        if not documents:
            console.print("[dim]Keine Todos gefunden.[/dim]")
            return

        # Rich table
        table = Table(title="Todos")
        table.add_column("Title", style="bold")
        table.add_column("Status")
        table.add_column("Prioritaet")
        table.add_column("Faellig")
        table.add_column("Pfad", style="dim")

        for doc in documents:
            fm = doc.frontmatter_raw
            status_val = str(fm.get("status", ""))
            prio_val = str(fm.get("prioritaet", ""))
            faellig_val = str(fm.get("faellig", "") or "")

            # Color status
            status_style = "green" if status_val == "erledigt" else "yellow"
            status_display = f"[{status_style}]{status_val}[/{status_style}]"

            # Color priority
            prio_styles = {"hoch": "red", "mittel": "yellow", "niedrig": "green"}
            prio_style = prio_styles.get(prio_val, "white")
            prio_display = f"[{prio_style}]{prio_val}[/{prio_style}]"

            rel_path = str(doc.path)

            table.add_row(doc.title, status_display, prio_display, faellig_val, rel_path)

        console.print(table)
        console.print(f"[dim]{_format_pagination_footer(page, effective_limit, total)}[/dim]")

    except Exception as e:
        _print_error(f"Todos konnten nicht geladen werden: {e}")
        raise SystemExit(1) from e


@todo.command("complete")
@click.argument("path")
@click.option(
    "--date",
    "erledigt_date",
    help="Erledigungsdatum (YYYY-MM-DD, today, yesterday, -1d, etc.)",
)
def todo_complete(path: str, erledigt_date: str | None) -> None:
    """Markiert Todo als erledigt."""
    try:
        complete_todo(path, erledigt_date=erledigt_date)
        date_info = f" (erledigt: {erledigt_date})" if erledigt_date else ""
        _print_success(f"Todo als erledigt markiert: {path}{date_info}")
    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e
    except ValueError as e:
        _print_error(f"Ungueltiges Datum: {e}")
        raise SystemExit(1) from e
    except Exception as e:
        _print_error(f"Todo konnte nicht abgeschlossen werden: {e}")
        raise SystemExit(1) from e


@todo.command("reopen")
@click.argument("path")
def todo_reopen(path: str) -> None:
    """Oeffnet erledigtes Todo wieder."""
    try:
        reopen_todo(path)
        _print_success(f"Todo wieder geoeffnet: {path}")
    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e
    except Exception as e:
        _print_error(f"Todo konnte nicht wieder geoeffnet werden: {e}")
        raise SystemExit(1) from e


@todo.command("show")
@click.argument("path")
def todo_show(path: str) -> None:
    """Zeigt Dateiinhalt (raw)."""
    try:
        file_path = _resolve_path(path)
        if not file_path.exists():
            raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")
        click.echo(file_path.read_text(encoding="utf-8"))
    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e


# =============================================================================
# Ereignis Commands
# =============================================================================


@click.group()
def ereignis() -> None:
    """Ereignis-Operationen: erstellen, auflisten."""


@ereignis.command("create")
@click.argument("title")
@click.option(
    "--date",
    "-d",
    "event_date",
    required=True,
    help="Datum (YYYY-MM-DD, today, +7d, etc.)",
)
@click.option("--time", "-t", "event_time", help="Uhrzeit (HH:MM)")
@click.option("--location", "-l", "location", help="Ort")
def ereignis_create(
    title: str,
    event_date: str,
    event_time: str | None,
    location: str | None,
) -> None:
    """Erstellt neues Ereignis."""
    try:
        datum = parse_relative_date(event_date)
        uhrzeit = parse_time_strict(event_time) if event_time else None

        path = create_ereignis(title=title, datum=datum, uhrzeit=uhrzeit, ort=location)
        settings = get_settings()
        rel_path = path.relative_to(settings.vault.path)
        _print_success(f"Ereignis erstellt: {rel_path}")

    except ValueError as e:
        _print_error(str(e))
        raise SystemExit(1) from e
    except Exception as e:
        _print_error(f"Ereignis konnte nicht erstellt werden: {e}")
        raise SystemExit(1) from e


@ereignis.command("list")
@click.option("--from", "date_from", help="Von Datum (YYYY-MM-DD, today, -7d, etc.)")
@click.option("--to", "date_to", help="Bis Datum")
@click.option("--limit", "-l", default=10, help="Max Ergebnisse (default: 10)")
@click.option("--all", "show_all", is_flag=True, help="Alle Ergebnisse anzeigen")
@click.option("--page", default=1, help="Seite fuer Pagination")
@click.option("--include-archived", is_flag=True, help="Archivierte einschliessen")
@click.option("--json", "as_json", is_flag=True, help="JSON-Ausgabe")
def ereignis_list(
    date_from: str | None,
    date_to: str | None,
    limit: int,
    show_all: bool,
    page: int,
    include_archived: bool,
    as_json: bool,
) -> None:
    """Listet Ereignisse."""
    try:
        effective_limit = 10000 if show_all else limit
        offset = (page - 1) * effective_limit

        documents, total = list_ereignisse(
            date_from=date_from,
            date_to=date_to,
            include_archived=include_archived,
            limit=effective_limit,
            offset=offset,
        )

        if as_json:
            items = []
            for doc in documents:
                items.append(
                    {
                        "title": doc.title,
                        "path": str(doc.path),
                        "datum": doc.frontmatter_raw.get("datum"),
                        "uhrzeit": doc.frontmatter_raw.get("uhrzeit"),
                        "ort": doc.frontmatter_raw.get("ort"),
                    }
                )
            _output_json(
                {
                    "items": items,
                    "total": total,
                    "page": page,
                    "limit": effective_limit,
                }
            )
            return

        if not documents:
            console.print("[dim]Keine Ereignisse gefunden.[/dim]")
            return

        table = Table(title="Ereignisse")
        table.add_column("Title", style="bold")
        table.add_column("Datum")
        table.add_column("Uhrzeit")
        table.add_column("Ort")
        table.add_column("Pfad", style="dim")

        for doc in documents:
            fm = doc.frontmatter_raw
            rel_path = str(doc.path)

            table.add_row(
                doc.title,
                str(fm.get("datum", "")),
                str(fm.get("uhrzeit", "") or ""),
                str(fm.get("ort", "") or ""),
                rel_path,
            )

        console.print(table)
        console.print(f"[dim]{_format_pagination_footer(page, effective_limit, total)}[/dim]")

    except Exception as e:
        _print_error(f"Ereignisse konnten nicht geladen werden: {e}")
        raise SystemExit(1) from e


@ereignis.command("show")
@click.argument("path")
def ereignis_show(path: str) -> None:
    """Zeigt Dateiinhalt (raw)."""
    try:
        file_path = _resolve_path(path)
        if not file_path.exists():
            raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")
        click.echo(file_path.read_text(encoding="utf-8"))
    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e


# =============================================================================
# Geschehnis Commands
# =============================================================================


@click.group()
def geschehnis() -> None:
    """Geschehnis-Operationen: erstellen, auflisten."""


@geschehnis.command("create")
@click.argument("title")
@click.option("--category", "-c", required=True, help="Kategorie (Freitext)")
def geschehnis_create(title: str, category: str) -> None:
    """Erstellt neues Geschehnis."""
    try:
        path = create_geschehnis(title=title, kategorie=category)
        settings = get_settings()
        rel_path = path.relative_to(settings.vault.path)
        _print_success(f"Geschehnis erstellt: {rel_path}")

    except Exception as e:
        _print_error(f"Geschehnis konnte nicht erstellt werden: {e}")
        raise SystemExit(1) from e


@geschehnis.command("list")
@click.option("--category", "-c", help="Nach Kategorie filtern")
@click.option("--limit", "-l", default=10, help="Max Ergebnisse (default: 10)")
@click.option("--all", "show_all", is_flag=True, help="Alle Ergebnisse anzeigen")
@click.option("--page", default=1, help="Seite fuer Pagination")
@click.option("--include-archived", is_flag=True, help="Archivierte einschliessen")
@click.option("--json", "as_json", is_flag=True, help="JSON-Ausgabe")
def geschehnis_list(
    category: str | None,
    limit: int,
    show_all: bool,
    page: int,
    include_archived: bool,
    as_json: bool,
) -> None:
    """Listet Geschehnisse."""
    try:
        effective_limit = 10000 if show_all else limit
        offset = (page - 1) * effective_limit

        documents, total = list_geschehnisse(
            kategorie=category,
            include_archived=include_archived,
            limit=effective_limit,
            offset=offset,
        )

        if as_json:
            items = []
            for doc in documents:
                items.append(
                    {
                        "title": doc.title,
                        "path": str(doc.path),
                        "datum": doc.frontmatter_raw.get("datum"),
                        "kategorie": doc.frontmatter_raw.get("kategorie"),
                    }
                )
            _output_json(
                {
                    "items": items,
                    "total": total,
                    "page": page,
                    "limit": effective_limit,
                }
            )
            return

        if not documents:
            console.print("[dim]Keine Geschehnisse gefunden.[/dim]")
            return

        table = Table(title="Geschehnisse")
        table.add_column("Title", style="bold")
        table.add_column("Datum")
        table.add_column("Kategorie")
        table.add_column("Pfad", style="dim")

        for doc in documents:
            fm = doc.frontmatter_raw
            rel_path = str(doc.path)

            table.add_row(
                doc.title,
                str(fm.get("datum", "")),
                str(fm.get("kategorie", "")),
                rel_path,
            )

        console.print(table)
        console.print(f"[dim]{_format_pagination_footer(page, effective_limit, total)}[/dim]")

    except Exception as e:
        _print_error(f"Geschehnisse konnten nicht geladen werden: {e}")
        raise SystemExit(1) from e


@geschehnis.command("show")
@click.argument("path")
def geschehnis_show(path: str) -> None:
    """Zeigt Dateiinhalt (raw)."""
    try:
        file_path = _resolve_path(path)
        if not file_path.exists():
            raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")
        click.echo(file_path.read_text(encoding="utf-8"))
    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e


# =============================================================================
# Daily Command
# =============================================================================


@click.command("daily")
@click.option("--date", "-d", "note_date", help="Datum (YYYY-MM-DD, today, yesterday, etc.)")
def daily(note_date: str | None) -> None:
    """Gibt Pfad zur Daily Note aus (erstellt wenn noetig)."""
    try:
        datum = parse_relative_date(note_date) if note_date else None
        path = get_or_create_daily_note(datum=datum)
        settings = get_settings()
        rel_path = path.relative_to(settings.vault.path)
        click.echo(str(rel_path))

    except ValueError as e:
        _print_error(str(e))
        raise SystemExit(1) from e
    except Exception as e:
        _print_error(f"Daily Note konnte nicht erstellt werden: {e}")
        raise SystemExit(1) from e


# =============================================================================
# Frontmatter Commands
# =============================================================================


@click.group()
def frontmatter_cmd() -> None:
    """Frontmatter-Operationen: anzeigen, lesen, setzen."""


@frontmatter_cmd.command("get")
@click.argument("path")
@click.argument("key")
def frontmatter_get(path: str, key: str) -> None:
    """Liest einzelnen Frontmatter-Wert."""
    try:
        fm = get_frontmatter(path)
        value = fm.get(key)
        if value is None:
            _print_error(f"Feld '{key}' nicht gefunden")
            raise SystemExit(1)
        click.echo(value)
    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e


@frontmatter_cmd.command("set")
@click.argument("path")
@click.argument("updates", nargs=-1)
def frontmatter_set(path: str, updates: tuple[str, ...]) -> None:
    """Setzt Frontmatter-Werte (key=value Paare)."""
    if not updates:
        _print_error("Keine Updates angegeben. Verwendung: frontmatter set <path> key=value ...")
        raise SystemExit(1)

    try:
        update_dict: dict[str, Any] = {}
        for update in updates:
            if "=" not in update:
                _print_error(f"Ungültiges Format: '{update}'. Erwartet: key=value")
                raise SystemExit(1)
            key, value = update.split("=", 1)
            update_dict[key.strip()] = value.strip()

        update_frontmatter(path, update_dict)
        _print_success(f"Frontmatter aktualisiert: {path}")

    except (DocumentNotFoundError, ValidationError) as e:
        _print_error(str(e))
        raise SystemExit(1) from e
    except Exception as e:
        _print_error(f"Frontmatter konnte nicht aktualisiert werden: {e}")
        raise SystemExit(1) from e


@frontmatter_cmd.command("show")
@click.argument("path")
@click.option("--json", "as_json", is_flag=True, help="JSON-Ausgabe")
def frontmatter_show(path: str, as_json: bool) -> None:
    """Zeigt alle Frontmatter-Werte."""
    try:
        fm = get_frontmatter(path)

        if as_json:
            _output_json(fm)
            return

        if not fm:
            console.print("[dim]Kein Frontmatter gefunden.[/dim]")
            return

        table = Table(title=f"Frontmatter: {path}")
        table.add_column("Feld", style="bold")
        table.add_column("Wert")

        for key, value in fm.items():
            table.add_row(key, str(value))

        console.print(table)

    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e


# =============================================================================
# Archive Command
# =============================================================================


@click.command("archive")
@click.argument("path")
def archive(path: str) -> None:
    """Archiviert Datei nach _archiv/."""
    try:
        archive_path = archive_file(path)
        settings = get_settings()
        rel_path = archive_path.relative_to(settings.vault.path)
        _print_success(f"Datei archiviert: {path} -> {rel_path}")

    except DocumentNotFoundError as e:
        _print_error(str(e))
        raise SystemExit(1) from e
    except Exception as e:
        _print_error(f"Datei konnte nicht archiviert werden: {e}")
        raise SystemExit(1) from e
