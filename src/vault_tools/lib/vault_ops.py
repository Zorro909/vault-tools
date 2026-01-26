"""CRUD operations for vault documents."""

from __future__ import annotations

import re
import shutil
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import frontmatter
from slugify import slugify as _slugify

from vault_tools.lib.config import get_settings
from vault_tools.lib.exceptions import DocumentNotFoundError, ParseError, ValidationError
from vault_tools.lib.logging import get_logger
from vault_tools.lib.parser import parse_file
from vault_tools.lib.templates import (
    render_daily_note,
    render_ereignis,
    render_geschehnis,
    render_todo,
)
from vault_tools.models.document import Document
from vault_tools.models.frontmatter import (
    FRONTMATTER_SCHEMAS,
    TodoPrioritaet,
    TodoStatus,
)

if TYPE_CHECKING:
    from vault_tools.lib.config import Settings

logger = get_logger(__name__)


# =============================================================================
# Helper Functions
# =============================================================================


def slugify(text: str) -> str:
    """Convert text to filesystem-safe filename.

    - Converts German umlauts: ä→ae, ö→oe, ü→ue, ß→ss
    - Converts spaces to hyphens
    - Keeps only a-z, 0-9, underscore
    - Converts to lowercase

    Args:
        text: The text to slugify

    Returns:
        Slugified string suitable for filenames
    """
    # First replace German umlauts
    replacements = [
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("ß", "ss"),
        ("Ä", "Ae"),
        ("Ö", "Oe"),
        ("Ü", "Ue"),
    ]
    result = text
    for old, new in replacements:
        result = result.replace(old, new)

    # Use python-slugify with custom regex to allow underscores
    return _slugify(result, lowercase=True, regex_pattern=r"[^a-z0-9_]+")


def parse_relative_date(value: str) -> date:
    """Parse relative date expressions.

    Supports:
    - today, tomorrow, yesterday
    - +Nd, -Nd (days)
    - +Nw, -Nw (weeks)
    - +Nm, -Nm (months, approximate as 30 days)
    - YYYY-MM-DD (ISO format)

    Args:
        value: Date string to parse

    Returns:
        Parsed date object

    Raises:
        ValueError: If format is not recognized
    """
    value = value.strip().lower()
    today = date.today()

    # Named dates
    if value == "today" or value == "heute":
        return today
    if value == "tomorrow" or value == "morgen":
        return today + timedelta(days=1)
    if value == "yesterday" or value == "gestern":
        return today - timedelta(days=1)

    # Relative patterns: +Nd, -Nd, +Nw, -Nw, +Nm, -Nm
    pattern = r"^([+-])(\d+)([dwm])$"
    match = re.match(pattern, value)
    if match:
        sign = 1 if match.group(1) == "+" else -1
        amount = int(match.group(2))
        unit = match.group(3)

        if unit == "d":
            return today + timedelta(days=sign * amount)
        elif unit == "w":
            return today + timedelta(weeks=sign * amount)
        elif unit == "m":
            # Approximate month as 30 days
            return today + timedelta(days=sign * amount * 30)

    # ISO format YYYY-MM-DD
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        pass

    # German format DD.MM.YYYY
    try:
        return datetime.strptime(value, "%d.%m.%Y").date()
    except ValueError:
        pass

    raise ValueError(f"Unbekanntes Datumsformat: {value}")


def parse_time_strict(value: str) -> time:
    """Parse time in strict HH:MM format.

    Args:
        value: Time string in HH:MM format

    Returns:
        Parsed time object

    Raises:
        ValueError: If format is not HH:MM
    """
    pattern = r"^(\d{1,2}):(\d{2})$"
    match = re.match(pattern, value.strip())
    if not match:
        raise ValueError(f"Ungültiges Zeitformat: {value}. Erwartet: HH:MM")

    hour = int(match.group(1))
    minute = int(match.group(2))

    if hour < 0 or hour > 23:
        raise ValueError(f"Ungültige Stunde: {hour}. Muss zwischen 0 und 23 liegen.")
    if minute < 0 or minute > 59:
        raise ValueError(f"Ungültige Minute: {minute}. Muss zwischen 0 und 59 liegen.")

    return time(hour, minute)


def get_unique_path(base_path: Path) -> Path:
    """Find unique path by adding numeric suffix if needed.

    title.md → title-2.md → title-3.md

    Args:
        base_path: The desired path

    Returns:
        A path that doesn't exist yet
    """
    if not base_path.exists():
        return base_path

    stem = base_path.stem
    suffix = base_path.suffix
    parent = base_path.parent

    counter = 2
    while True:
        new_path = parent / f"{stem}-{counter}{suffix}"
        if not new_path.exists():
            return new_path
        counter += 1


def get_archive_path(original_path: Path, settings: Settings | None = None) -> Path:
    """Generate archive path with timestamp suffix if needed.

    todos/x.md → _archiv/todos/x.md
    If exists: _archiv/todos/x-20260118-143022.md

    Args:
        original_path: The original file path (relative to vault)
        settings: Optional settings (uses get_settings() if not provided)

    Returns:
        Archive path
    """
    if settings is None:
        settings = get_settings()

    vault_path = settings.vault.path
    archive_folder = settings.vault.folders.archive

    # Calculate relative path from vault
    try:
        rel_path = original_path.relative_to(vault_path)
    except ValueError:
        rel_path = original_path

    # Build archive path
    archive_base = vault_path / archive_folder / rel_path

    if not archive_base.exists():
        return archive_base

    # Add timestamp suffix
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    stem = archive_base.stem
    suffix = archive_base.suffix
    parent = archive_base.parent

    return parent / f"{stem}-{timestamp}{suffix}"


def _resolve_vault_path(path: str | Path, settings: Settings | None = None) -> Path:
    """Resolve a path relative to vault root.

    Args:
        path: Path (relative to vault or absolute)
        settings: Optional settings

    Returns:
        Absolute path
    """
    if settings is None:
        settings = get_settings()

    path = Path(path)
    if path.is_absolute():
        return path
    return settings.vault.path / path


def _get_doc_type_from_path(path: Path, settings: Settings | None = None) -> str:
    """Detect document type from path.

    Args:
        path: File path
        settings: Optional settings

    Returns:
        Document type string
    """
    if settings is None:
        settings = get_settings()

    vault_path = settings.vault.path
    folders = settings.vault.folders

    try:
        rel_path = path.relative_to(vault_path)
    except ValueError:
        return "unknown"

    parts = rel_path.parts
    if not parts:
        return "unknown"

    first_part = parts[0]

    if first_part == folders.todos:
        return "todo"
    elif first_part == folders.ereignisse:
        return "ereignis"
    elif first_part == folders.geschehnisse:
        return "geschehnis"
    elif first_part == folders.daily:
        return "taegliche-notiz"

    return "unknown"


def _warn_if_date_suspicious(d: date, field_name: str) -> None:
    """Log warning if date seems suspicious (e.g., in the past)."""
    today = date.today()
    if d < today:
        logger.warning(
            f"Warnung: {field_name} liegt in der Vergangenheit",
            date=str(d),
            today=str(today),
        )


def _try_sync_index(path: Path) -> None:
    """Try to update the search index for a file.

    Warns if database is not available.
    """
    try:
        # Import here to avoid circular imports and allow offline operation
        from vault_tools.lib.indexer import create_indexer
        from vault_tools.lib.storage import create_storage

        settings = get_settings()
        storage = create_storage(settings.database.connection_string)
        storage.connect()

        if not storage.is_available():
            logger.warning(
                "Datenbank nicht verfuegbar - Index wird nicht aktualisiert",
                path=str(path),
            )
            return

        indexer = create_indexer(storage, settings)
        indexer.index_document(path)
        logger.debug("Index aktualisiert", path=str(path))
        storage.close()

    except Exception as e:
        logger.warning(
            "Index-Aktualisierung fehlgeschlagen",
            path=str(path),
            error=str(e),
        )


# =============================================================================
# CRUD Functions
# =============================================================================


def create_todo(
    title: str,
    prioritaet: TodoPrioritaet | str = TodoPrioritaet.MITTEL,
    faellig: date | str | None = None,
    body: str | None = None,
    settings: Settings | None = None,
) -> Path:
    """Create a new todo document.

    Args:
        title: Todo title
        prioritaet: Priority level (hoch/mittel/niedrig)
        faellig: Optional due date (date or string)
        body: Optional body content
        settings: Optional settings

    Returns:
        Path to created file (relative to vault)
    """
    if settings is None:
        settings = get_settings()

    # Convert string priority to enum
    if isinstance(prioritaet, str):
        prioritaet = TodoPrioritaet.from_string(prioritaet)

    # Parse due date if string
    if isinstance(faellig, str):
        faellig = parse_relative_date(faellig)

    # Warn if due date is in the past
    if faellig:
        _warn_if_date_suspicious(faellig, "Faelligkeitsdatum")

    # Generate filename and path
    filename = f"{slugify(title)}.md"
    folder = settings.vault.path / settings.vault.folders.todos
    folder.mkdir(parents=True, exist_ok=True)

    file_path = get_unique_path(folder / filename)

    # Render and write
    content = render_todo(title=title, prioritaet=prioritaet, faellig=faellig, body=body)
    file_path.write_text(content, encoding="utf-8")

    logger.info("Todo erstellt", path=str(file_path.relative_to(settings.vault.path)))
    return file_path


def create_ereignis(
    title: str,
    datum: date | str,
    uhrzeit: time | str | None = None,
    ort: str | None = None,
    settings: Settings | None = None,
) -> Path:
    """Create a new ereignis (event) document.

    Args:
        title: Event title
        datum: Event date
        uhrzeit: Optional event time (HH:MM format)
        ort: Optional location
        settings: Optional settings

    Returns:
        Path to created file
    """
    if settings is None:
        settings = get_settings()

    # Parse date if string
    if isinstance(datum, str):
        datum = parse_relative_date(datum)

    # Parse time if string
    if isinstance(uhrzeit, str):
        uhrzeit = parse_time_strict(uhrzeit)

    # Generate filename: YYYY-MM-DD-title.md
    date_str = datum.strftime("%Y-%m-%d")
    filename = f"{date_str}-{slugify(title)}.md"
    folder = settings.vault.path / settings.vault.folders.ereignisse
    folder.mkdir(parents=True, exist_ok=True)

    file_path = get_unique_path(folder / filename)

    # Render and write
    content = render_ereignis(title=title, datum=datum, uhrzeit=uhrzeit, ort=ort)
    file_path.write_text(content, encoding="utf-8")

    logger.info("Ereignis erstellt", path=str(file_path.relative_to(settings.vault.path)))
    return file_path


def create_geschehnis(
    title: str,
    kategorie: str,
    datum: date | str | None = None,
    settings: Settings | None = None,
) -> Path:
    """Create a new geschehnis (occurrence) document.

    Args:
        title: Occurrence title
        kategorie: Category (free text)
        datum: Date (defaults to today)
        settings: Optional settings

    Returns:
        Path to created file
    """
    if settings is None:
        settings = get_settings()

    # Parse date if string, default to today
    if datum is None:
        datum = date.today()
    elif isinstance(datum, str):
        datum = parse_relative_date(datum)

    # Generate filename: YYYY-MM-DD-title.md
    date_str = datum.strftime("%Y-%m-%d")
    filename = f"{date_str}-{slugify(title)}.md"
    folder = settings.vault.path / settings.vault.folders.geschehnisse
    folder.mkdir(parents=True, exist_ok=True)

    file_path = get_unique_path(folder / filename)

    # Render and write
    content = render_geschehnis(title=title, kategorie=kategorie, datum=datum)
    file_path.write_text(content, encoding="utf-8")

    logger.info("Geschehnis erstellt", path=str(file_path.relative_to(settings.vault.path)))
    return file_path


def get_or_create_daily_note(
    datum: date | str | None = None,
    settings: Settings | None = None,
) -> Path:
    """Get or create a daily note for the given date.

    Args:
        datum: Date (defaults to today)
        settings: Optional settings

    Returns:
        Path to daily note file
    """
    if settings is None:
        settings = get_settings()

    # Parse date if string, default to today
    if datum is None:
        datum = date.today()
    elif isinstance(datum, str):
        datum = parse_relative_date(datum)

    # Generate filename: YYYY-MM-DD.md
    filename = f"{datum.strftime('%Y-%m-%d')}.md"
    folder = settings.vault.path / settings.vault.folders.daily
    folder.mkdir(parents=True, exist_ok=True)

    file_path = folder / filename

    if file_path.exists():
        logger.debug("Daily Note existiert bereits", path=str(file_path))
        return file_path

    # Create new daily note
    content = render_daily_note(datum=datum)
    file_path.write_text(content, encoding="utf-8")

    logger.info(
        "Daily Note erstellt",
        path=str(file_path.relative_to(settings.vault.path)),
    )
    return file_path


def complete_todo(
    path: str | Path,
    erledigt_date: date | str | None = None,
    sync_index: bool = True,
    settings: Settings | None = None,
) -> None:
    """Mark a todo as completed.

    Sets status to 'erledigt' and adds 'erledigt' date.

    Args:
        path: Path to todo file (relative to vault)
        erledigt_date: Completion date (default: today). Accepts date, ISO string, or relative date.
        sync_index: Whether to update search index
        settings: Optional settings
    """
    if settings is None:
        settings = get_settings()

    file_path = _resolve_vault_path(path, settings)

    if not file_path.exists():
        raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")

    # Parse completion date
    if erledigt_date is None:
        completion_date = date.today()
    elif isinstance(erledigt_date, str):
        completion_date = parse_relative_date(erledigt_date)
    else:
        completion_date = erledigt_date

    # Load and update frontmatter
    post = frontmatter.load(file_path)
    post["status"] = "erledigt"
    post["erledigt"] = completion_date.strftime("%Y-%m-%d")

    # Write back
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(frontmatter.dumps(post))

    logger.info("Todo als erledigt markiert", path=str(path), erledigt=str(completion_date))

    if sync_index:
        _try_sync_index(file_path)


def reopen_todo(
    path: str | Path,
    sync_index: bool = True,
    settings: Settings | None = None,
) -> None:
    """Reopen a completed todo.

    Sets status back to 'offen' and removes 'erledigt' date.

    Args:
        path: Path to todo file (relative to vault)
        sync_index: Whether to update search index
        settings: Optional settings
    """
    if settings is None:
        settings = get_settings()

    file_path = _resolve_vault_path(path, settings)

    if not file_path.exists():
        raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")

    # Load and update frontmatter
    post = frontmatter.load(file_path)
    post["status"] = "offen"

    # Remove erledigt date if present
    if "erledigt" in post:
        del post["erledigt"]

    # Write back
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(frontmatter.dumps(post))

    logger.info("Todo wieder geoeffnet", path=str(path))

    if sync_index:
        _try_sync_index(file_path)


def get_frontmatter(
    path: str | Path,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Read frontmatter from a file.

    Args:
        path: Path to file (relative to vault)
        settings: Optional settings

    Returns:
        Frontmatter as dictionary
    """
    if settings is None:
        settings = get_settings()

    file_path = _resolve_vault_path(path, settings)

    if not file_path.exists():
        raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")

    post = frontmatter.load(file_path)
    return dict(post.metadata)


def update_frontmatter(
    path: str | Path,
    updates: dict[str, Any],
    settings: Settings | None = None,
) -> None:
    """Update frontmatter fields in a file.

    Only allows fields defined in the document type's schema.

    Args:
        path: Path to file (relative to vault)
        updates: Dictionary of field updates
        settings: Optional settings

    Raises:
        ValidationError: If field is not in schema
    """
    if settings is None:
        settings = get_settings()

    file_path = _resolve_vault_path(path, settings)

    if not file_path.exists():
        raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")

    # Detect document type and get schema
    doc_type = _get_doc_type_from_path(file_path, settings)
    schema = FRONTMATTER_SCHEMAS.get(doc_type)

    if schema:
        # Get allowed field names from schema
        allowed_fields = set(schema.model_fields.keys())

        for key in updates:
            if key not in allowed_fields:
                raise ValidationError(
                    field=key,
                    value=updates[key],
                    reason=f"Unbekanntes Feld fuer Dokumenttyp '{doc_type}'. "
                    f"Erlaubte Felder: {', '.join(sorted(allowed_fields))}",
                )

    # Load and update
    post = frontmatter.load(file_path)

    for key, value in updates.items():
        # Convert dates to strings
        if isinstance(value, date):
            value = value.strftime("%Y-%m-%d")
        elif isinstance(value, time):
            value = value.strftime("%H:%M")
        post[key] = value

    # Write back
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(frontmatter.dumps(post))

    logger.info(
        "Frontmatter aktualisiert",
        path=str(path),
        fields=list(updates.keys()),
    )


def archive_file(
    path: str | Path,
    settings: Settings | None = None,
) -> Path:
    """Archive a file by moving it to _archiv/.

    Preserves folder structure. Adds timestamp suffix if destination exists.

    Args:
        path: Path to file (relative to vault)
        settings: Optional settings

    Returns:
        Path to archived file
    """
    if settings is None:
        settings = get_settings()

    file_path = _resolve_vault_path(path, settings)

    if not file_path.exists():
        raise DocumentNotFoundError(f"Datei nicht gefunden: {path}")

    archive_path = get_archive_path(file_path, settings)

    # Ensure archive directory exists
    archive_path.parent.mkdir(parents=True, exist_ok=True)

    # Move file
    shutil.move(str(file_path), str(archive_path))

    logger.info(
        "Datei archiviert",
        original=str(path),
        archive=str(archive_path.relative_to(settings.vault.path)),
    )

    return archive_path


# =============================================================================
# List Functions
# =============================================================================


def _list_documents_in_folder(
    folder: Path,
    include_archived: bool = False,
    archive_folder: str = "_archiv",
) -> list[Path]:
    """List all markdown files in a folder.

    Args:
        folder: Folder to search
        include_archived: Whether to include archived files
        archive_folder: Name of archive folder

    Returns:
        List of file paths
    """
    if not folder.exists():
        return []

    files = list(folder.glob("**/*.md"))

    if not include_archived:
        files = [f for f in files if archive_folder not in f.parts]

    return files


def _sort_documents(
    documents: list[Document],
    doc_type: str,
) -> list[Document]:
    """Sort documents by date, then priority.

    Args:
        documents: List of documents
        doc_type: Document type

    Returns:
        Sorted list
    """

    def get_sort_key(doc: Document) -> tuple[str, int]:
        fm = doc.frontmatter_raw

        # Get date field based on doc type
        date_val = ""
        if doc_type == "todo":
            date_val = str(fm.get("faellig", "") or fm.get("erstellt", "") or "")
        elif doc_type in ("ereignis", "geschehnis", "taegliche-notiz"):
            date_val = str(fm.get("datum", "") or "")

        # Get priority (only for todos)
        priority_order = {"hoch": 0, "mittel": 1, "niedrig": 2}
        priority = 1  # default mittel
        if doc_type == "todo":
            prio_val = str(fm.get("prioritaet", "mittel")).lower()
            priority = priority_order.get(prio_val, 1)

        return (date_val, priority)

    return sorted(documents, key=get_sort_key, reverse=True)


def list_todos(
    status: TodoStatus | str | None = None,
    prioritaet: TodoPrioritaet | str | None = None,
    include_archived: bool = False,
    limit: int = 10,
    offset: int = 0,
    settings: Settings | None = None,
) -> tuple[list[Document], int]:
    """List todos with optional filters.

    Args:
        status: Filter by status (offen/erledigt)
        prioritaet: Filter by priority (hoch/mittel/niedrig)
        include_archived: Include archived files
        limit: Maximum results to return
        offset: Offset for pagination
        settings: Optional settings

    Returns:
        Tuple of (documents, total_count)
    """
    if settings is None:
        settings = get_settings()

    folder = settings.vault.path / settings.vault.folders.todos
    archive_folder = settings.vault.folders.archive

    files = _list_documents_in_folder(folder, include_archived, archive_folder)

    # Also check archive if requested
    if include_archived:
        archive_path = settings.vault.path / archive_folder / settings.vault.folders.todos
        files.extend(_list_documents_in_folder(archive_path, True, archive_folder))

    # Parse all files
    documents: list[Document] = []
    for file_path in files:
        try:
            doc = parse_file(file_path, vault_path=settings.vault.path)
            documents.append(doc)
        except ParseError:
            logger.warning("Datei konnte nicht geparst werden", path=str(file_path))
            continue

    # Apply filters
    if status is not None:
        status_val = status.value if hasattr(status, "value") else str(status).lower()
        documents = [
            d for d in documents if str(d.frontmatter_raw.get("status", "")).lower() == status_val
        ]

    if prioritaet is not None:
        prio_val = prioritaet.value if hasattr(prioritaet, "value") else str(prioritaet).lower()
        documents = [
            d for d in documents if str(d.frontmatter_raw.get("prioritaet", "")).lower() == prio_val
        ]

    # Sort
    documents = _sort_documents(documents, "todo")

    # Paginate
    total = len(documents)
    documents = documents[offset : offset + limit]

    return documents, total


def list_ereignisse(
    date_from: date | str | None = None,
    date_to: date | str | None = None,
    include_archived: bool = False,
    limit: int = 10,
    offset: int = 0,
    settings: Settings | None = None,
) -> tuple[list[Document], int]:
    """List ereignisse (events) with optional date filter.

    Args:
        date_from: Start date filter
        date_to: End date filter
        include_archived: Include archived files
        limit: Maximum results to return
        offset: Offset for pagination
        settings: Optional settings

    Returns:
        Tuple of (documents, total_count)
    """
    if settings is None:
        settings = get_settings()

    # Parse date filters
    if isinstance(date_from, str):
        date_from = parse_relative_date(date_from)
    if isinstance(date_to, str):
        date_to = parse_relative_date(date_to)

    folder = settings.vault.path / settings.vault.folders.ereignisse
    archive_folder = settings.vault.folders.archive

    files = _list_documents_in_folder(folder, include_archived, archive_folder)

    if include_archived:
        archive_path = settings.vault.path / archive_folder / settings.vault.folders.ereignisse
        files.extend(_list_documents_in_folder(archive_path, True, archive_folder))

    # Parse all files
    documents: list[Document] = []
    for file_path in files:
        try:
            doc = parse_file(file_path, vault_path=settings.vault.path)
            documents.append(doc)
        except ParseError:
            logger.warning("Datei konnte nicht geparst werden", path=str(file_path))
            continue

    # Apply date filters
    if date_from is not None or date_to is not None:
        filtered = []
        for doc in documents:
            datum_str = doc.frontmatter_raw.get("datum")
            if not datum_str:
                continue

            try:
                if isinstance(datum_str, date):
                    doc_date = datum_str
                else:
                    doc_date = datetime.strptime(str(datum_str), "%Y-%m-%d").date()

                if date_from and doc_date < date_from:
                    continue
                if date_to and doc_date > date_to:
                    continue
                filtered.append(doc)
            except (ValueError, TypeError):
                continue
        documents = filtered

    # Sort
    documents = _sort_documents(documents, "ereignis")

    # Paginate
    total = len(documents)
    documents = documents[offset : offset + limit]

    return documents, total


def list_geschehnisse(
    kategorie: str | None = None,
    include_archived: bool = False,
    limit: int = 10,
    offset: int = 0,
    settings: Settings | None = None,
) -> tuple[list[Document], int]:
    """List geschehnisse (occurrences) with optional category filter.

    Args:
        kategorie: Filter by category
        include_archived: Include archived files
        limit: Maximum results to return
        offset: Offset for pagination
        settings: Optional settings

    Returns:
        Tuple of (documents, total_count)
    """
    if settings is None:
        settings = get_settings()

    folder = settings.vault.path / settings.vault.folders.geschehnisse
    archive_folder = settings.vault.folders.archive

    files = _list_documents_in_folder(folder, include_archived, archive_folder)

    if include_archived:
        archive_path = settings.vault.path / archive_folder / settings.vault.folders.geschehnisse
        files.extend(_list_documents_in_folder(archive_path, True, archive_folder))

    # Parse all files
    documents: list[Document] = []
    for file_path in files:
        try:
            doc = parse_file(file_path, vault_path=settings.vault.path)
            documents.append(doc)
        except ParseError:
            logger.warning("Datei konnte nicht geparst werden", path=str(file_path))
            continue

    # Apply category filter
    if kategorie is not None:
        kategorie_lower = kategorie.lower()
        documents = [
            d
            for d in documents
            if str(d.frontmatter_raw.get("kategorie", "")).lower() == kategorie_lower
        ]

    # Sort
    documents = _sort_documents(documents, "geschehnis")

    # Paginate
    total = len(documents)
    documents = documents[offset : offset + limit]

    return documents, total
