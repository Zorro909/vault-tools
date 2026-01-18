"""Jinja2 template engine for vault document generation."""

from __future__ import annotations

from datetime import date, time
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from jinja2 import Environment, FileSystemLoader, select_autoescape

from vault_tools.lib.logging import get_logger

if TYPE_CHECKING:
    from vault_tools.models.frontmatter import TodoPrioritaet

logger = get_logger(__name__)

# German weekday names (Monday = 0)
GERMAN_WEEKDAYS = [
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
]


def _get_templates_dir() -> Path:
    """Get the templates directory path."""
    # Templates are at project root/templates/
    lib_dir = Path(__file__).parent
    project_root = lib_dir.parent.parent.parent
    templates_dir = project_root / "templates"
    return templates_dir


@lru_cache(maxsize=1)
def get_template_env() -> Environment:
    """Create and cache Jinja2 Environment with template path."""
    templates_dir = _get_templates_dir()
    logger.debug("Loading templates from", path=str(templates_dir))

    env = Environment(
        loader=FileSystemLoader(templates_dir),
        autoescape=select_autoescape(default=False),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    return env


def render_template(template_name: str, **context: object) -> str:
    """Render a template with the given context."""
    env = get_template_env()
    template = env.get_template(template_name)
    return template.render(**context)


def format_date(d: date) -> str:
    """Format date as YYYY-MM-DD."""
    return d.strftime("%Y-%m-%d")


def format_date_german(d: date) -> str:
    """Format date in German style: DD.MM.YYYY."""
    return d.strftime("%d.%m.%Y")


def format_time(t: time | None) -> str:
    """Format time as HH:MM or empty string."""
    if t is None:
        return ""
    return t.strftime("%H:%M")


def get_weekday_german(d: date) -> str:
    """Get German weekday name for a date."""
    return GERMAN_WEEKDAYS[d.weekday()]


def render_todo(
    title: str,
    prioritaet: TodoPrioritaet | str,
    faellig: date | None = None,
    erstellt: date | None = None,
    body: str | None = None,
) -> str:
    """Render a todo document from template.

    Args:
        title: The todo title
        prioritaet: Priority level (hoch/mittel/niedrig)
        faellig: Optional due date
        erstellt: Creation date (defaults to today)
        body: Optional body content

    Returns:
        Rendered markdown content
    """
    if erstellt is None:
        erstellt = date.today()

    # Convert enum to string value if needed
    prioritaet_str = str(prioritaet.value) if hasattr(prioritaet, "value") else str(prioritaet)

    return render_template(
        "todo.md.j2",
        title=title,
        prioritaet=prioritaet_str,
        faellig=format_date(faellig) if faellig else "",
        erstellt=format_date(erstellt),
        body=body,
    )


def render_ereignis(
    title: str,
    datum: date,
    uhrzeit: time | None = None,
    ort: str | None = None,
    erstellt: date | None = None,
) -> str:
    """Render an ereignis (event) document from template.

    Args:
        title: The event title
        datum: Event date
        uhrzeit: Optional event time
        ort: Optional location
        erstellt: Creation date (defaults to today)

    Returns:
        Rendered markdown content
    """
    if erstellt is None:
        erstellt = date.today()

    return render_template(
        "ereignis.md.j2",
        title=title,
        datum=format_date(datum),
        uhrzeit=format_time(uhrzeit),
        ort=ort or "",
        erstellt=format_date(erstellt),
    )


def render_geschehnis(
    title: str,
    kategorie: str,
    datum: date | None = None,
) -> str:
    """Render a geschehnis (occurrence) document from template.

    Args:
        title: The occurrence title
        kategorie: Category (free text)
        datum: Date (defaults to today)

    Returns:
        Rendered markdown content
    """
    if datum is None:
        datum = date.today()

    return render_template(
        "geschehnis.md.j2",
        title=title,
        datum=format_date(datum),
        kategorie=kategorie,
    )


def render_daily_note(datum: date | None = None) -> str:
    """Render a daily note document from template.

    Args:
        datum: Date for the daily note (defaults to today)

    Returns:
        Rendered markdown content
    """
    if datum is None:
        datum = date.today()

    wochentag = get_weekday_german(datum)
    datum_formatiert = format_date_german(datum)

    return render_template(
        "daily_note.md.j2",
        datum=format_date(datum),
        wochentag=wochentag,
        datum_formatiert=datum_formatiert,
    )
