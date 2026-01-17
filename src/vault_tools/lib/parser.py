"""Markdown and frontmatter parser for vault-tools."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import frontmatter
from pydantic import ValidationError as PydanticValidationError

from vault_tools.lib.exceptions import ParseError, ValidationError
from vault_tools.lib.logging import get_logger
from vault_tools.models.document import Document, Section
from vault_tools.models.frontmatter import (
    BaseFrontmatter,
    FRONTMATTER_SCHEMAS,
    validate_frontmatter,
)

logger = get_logger(__name__)

# Regex patterns
WIKILINK_PATTERN = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")
DATAVIEW_BLOCK_PATTERN = re.compile(
    r"```dataview\s*\n.*?\n```", re.DOTALL | re.IGNORECASE
)
DATAVIEW_INLINE_PATTERN = re.compile(r"`=.*?`")
HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

# Document type detection patterns
DOC_TYPE_PATTERNS: dict[str, re.Pattern[str]] = {
    "taegliche-notiz": re.compile(r"^\d{4}-\d{2}-\d{2}$"),
    "todo": re.compile(r".*"),  # Default for todos folder
    "ereignis": re.compile(r".*"),  # Default for ereignisse folder
    "geschehnis": re.compile(r".*"),  # Default for geschehnisse folder
}

# Folder to document type mapping
FOLDER_DOC_TYPE_MAP: dict[str, str] = {
    "taegliche-notizen": "taegliche-notiz",
    "todos": "todo",
    "ereignisse": "ereignis",
    "geschehnisse": "geschehnis",
}


def detect_doc_type(path: Path) -> str:
    """
    Detect document type from path.

    Args:
        path: Path to the document (relative or absolute)

    Returns:
        Document type string
    """
    parts = path.parts

    # Check folder-based detection
    for folder, doc_type in FOLDER_DOC_TYPE_MAP.items():
        if folder in parts:
            return doc_type

    # Default based on filename pattern
    filename = path.stem
    if DOC_TYPE_PATTERNS["taegliche-notiz"].match(filename):
        return "taegliche-notiz"

    return "unknown"


def parse_file(path: Path, vault_path: Path | None = None) -> Document:
    """
    Parse a markdown file and return a Document.

    Args:
        path: Path to the markdown file
        vault_path: Optional vault root path for relative path calculation

    Returns:
        Parsed Document object

    Raises:
        ParseError: If the file cannot be parsed
        FileNotFoundError: If the file does not exist
    """
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    try:
        raw_content = path.read_text(encoding="utf-8")
    except Exception as e:
        raise ParseError(path, f"Failed to read file: {e}") from e

    # Calculate relative path
    if vault_path:
        try:
            relative_path = path.relative_to(vault_path)
        except ValueError:
            relative_path = path
    else:
        relative_path = path

    # Detect document type
    doc_type = detect_doc_type(relative_path)

    # Parse frontmatter and body
    try:
        fm_data, body = extract_frontmatter(raw_content)
    except Exception as e:
        raise ParseError(path, f"Failed to parse frontmatter: {e}") from e

    # Clean body content
    clean_body = remove_dataview(body)

    # Extract links
    links = extract_links(clean_body)

    # Extract sections
    sections = extract_sections(clean_body)

    # Extract title from first heading or filename
    title = extract_title(clean_body, path)

    # Count tokens
    token_count = count_tokens(clean_body)

    # Generate document ID
    doc_id = str(relative_path.with_suffix(""))

    # Get file modification time
    file_mtime = datetime.fromtimestamp(path.stat().st_mtime)

    # Validate frontmatter if possible
    validated_fm: BaseFrontmatter | None = None
    fm_raw = fm_data.copy() if fm_data else {}

    if fm_data and doc_type in FRONTMATTER_SCHEMAS:
        # Try auto-repair first
        repaired_fm, warnings = repair_frontmatter(fm_data, doc_type)
        for warning in warnings:
            logger.warning("frontmatter_repaired", path=str(path), warning=warning)

        try:
            validated_fm = validate_frontmatter(repaired_fm, doc_type)
        except PydanticValidationError as e:
            logger.warning(
                "frontmatter_validation_failed",
                path=str(path),
                errors=str(e.errors()),
            )
            # Keep raw frontmatter, no validated model

    return Document(
        id=doc_id,
        path=relative_path,
        doc_type=doc_type,
        title=title,
        content=clean_body,
        raw_content=raw_content,
        frontmatter=validated_fm,
        frontmatter_raw=fm_raw,
        links=links,
        sections=sections,
        token_count=token_count,
        file_mtime=file_mtime,
    )


def extract_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """
    Extract YAML frontmatter from markdown content.

    Args:
        content: Raw markdown content

    Returns:
        Tuple of (frontmatter dict, body without frontmatter)
    """
    post = frontmatter.loads(content)
    return dict(post.metadata), post.content


def extract_body(content: str) -> str:
    """
    Extract body content without frontmatter.

    Args:
        content: Raw markdown content

    Returns:
        Body content without frontmatter
    """
    _, body = extract_frontmatter(content)
    return body


def extract_links(content: str) -> list[str]:
    """
    Extract wikilinks from content.

    Args:
        content: Markdown content

    Returns:
        List of link targets (without aliases)
    """
    matches = WIKILINK_PATTERN.findall(content)
    # Normalize and deduplicate
    seen: set[str] = set()
    links: list[str] = []
    for match in matches:
        normalized = match.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            links.append(normalized)
    return links


def extract_sections(content: str) -> list[Section]:
    """
    Extract sections from content, split by headings.

    Args:
        content: Markdown content

    Returns:
        List of Section objects
    """
    lines = content.split("\n")
    sections: list[Section] = []

    current_heading: str | None = None
    current_level: int = 0
    current_start: int = 0
    current_lines: list[str] = []

    for i, line in enumerate(lines):
        match = HEADING_PATTERN.match(line)
        if match:
            # Save previous section if exists
            if current_heading is not None:
                sections.append(
                    Section(
                        heading=current_heading,
                        level=current_level,
                        content="\n".join(current_lines).strip(),
                        start_line=current_start,
                        end_line=i - 1,
                    )
                )

            # Start new section
            current_heading = match.group(2).strip()
            current_level = len(match.group(1))
            current_start = i
            current_lines = []
        elif current_heading is not None:
            current_lines.append(line)

    # Save last section
    if current_heading is not None:
        sections.append(
            Section(
                heading=current_heading,
                level=current_level,
                content="\n".join(current_lines).strip(),
                start_line=current_start,
                end_line=len(lines) - 1,
            )
        )

    return sections


def remove_dataview(content: str) -> str:
    """
    Remove Dataview plugin syntax from content.

    Removes both block queries (```dataview...```) and inline queries (`=...`).

    Args:
        content: Markdown content

    Returns:
        Content with Dataview syntax removed
    """
    # Remove block queries
    content = DATAVIEW_BLOCK_PATTERN.sub("", content)

    # Remove inline queries
    content = DATAVIEW_INLINE_PATTERN.sub("", content)

    # Clean up extra blank lines
    content = re.sub(r"\n{3,}", "\n\n", content)

    return content.strip()


def count_tokens(text: str) -> int:
    """
    Approximate token count for text.

    Uses a simple character-based approximation (chars/4).
    For more accuracy, use the actual tokenizer later.

    Args:
        text: Text to count tokens for

    Returns:
        Approximate token count
    """
    # Simple approximation: ~4 characters per token on average
    # This is conservative and works for most languages
    return len(text) // 4


def extract_title(content: str, path: Path) -> str:
    """
    Extract title from content or path.

    Looks for first H1 heading, then falls back to filename.

    Args:
        content: Markdown content
        path: File path

    Returns:
        Document title
    """
    # Look for first H1 heading
    match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if match:
        return match.group(1).strip()

    # Fall back to filename
    return path.stem.replace("-", " ").title()


def repair_frontmatter(
    fm: dict[str, Any], doc_type: str
) -> tuple[dict[str, Any], list[str]]:
    """
    Attempt to repair common frontmatter issues.

    Returns:
        Tuple of (repaired frontmatter, list of warning messages)
    """
    warnings: list[str] = []
    repaired = fm.copy()

    # Date fields to check
    date_fields = ["datum", "faellig", "erstellt", "erledigt"]

    for field in date_fields:
        if field in repaired and isinstance(repaired[field], str):
            original = repaired[field]
            # Check for German date format (DD.MM.YYYY)
            match = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", original)
            if match:
                day, month, year = match.groups()
                repaired[field] = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
                warnings.append(
                    f"Date '{field}' corrected from '{original}' to '{repaired[field]}'"
                )

    # Status normalization (for todos)
    if "status" in repaired and isinstance(repaired["status"], str):
        original_status = repaired["status"]
        status_map: dict[str, str] = {
            "open": "offen",
            "done": "erledigt",
            "closed": "erledigt",
            "todo": "offen",
            "completed": "erledigt",
            "pending": "offen",
        }
        normalized = original_status.lower().strip()
        if normalized in status_map:
            repaired["status"] = status_map[normalized]
            warnings.append(
                f"Status normalized from '{original_status}' to '{repaired['status']}'"
            )

    # Priority normalization (for todos)
    if "prioritaet" in repaired and isinstance(repaired["prioritaet"], str):
        original_prio = repaired["prioritaet"]
        prio_map: dict[str, str] = {
            "low": "niedrig",
            "medium": "mittel",
            "high": "hoch",
            "1": "niedrig",
            "2": "mittel",
            "3": "hoch",
        }
        normalized = original_prio.lower().strip()
        if normalized in prio_map:
            repaired["prioritaet"] = prio_map[normalized]
            warnings.append(
                f"Priority normalized from '{original_prio}' to '{repaired['prioritaet']}'"
            )

    # Add missing defaults based on doc_type
    if doc_type == "todo":
        if "status" not in repaired:
            repaired["status"] = "offen"
            warnings.append("Added default status: offen")
        if "prioritaet" not in repaired:
            repaired["prioritaet"] = "mittel"
            warnings.append("Added default priority: mittel")

    return repaired, warnings


def validate_and_repair_file(
    path: Path, vault_path: Path | None = None
) -> tuple[Document, list[str]]:
    """
    Parse a file with validation and collect all warnings.

    This is useful for batch processing where you want to
    collect all repair warnings without failing.

    Args:
        path: Path to the file
        vault_path: Optional vault root path

    Returns:
        Tuple of (Document, list of warnings)

    Raises:
        ParseError: If the file cannot be parsed at all
    """
    warnings: list[str] = []

    # First pass: parse without validation to get raw frontmatter
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    raw_content = path.read_text(encoding="utf-8")

    if vault_path:
        try:
            relative_path = path.relative_to(vault_path)
        except ValueError:
            relative_path = path
    else:
        relative_path = path

    doc_type = detect_doc_type(relative_path)
    fm_data, body = extract_frontmatter(raw_content)

    # Repair frontmatter
    if fm_data and doc_type in FRONTMATTER_SCHEMAS:
        repaired_fm, repair_warnings = repair_frontmatter(fm_data, doc_type)
        warnings.extend(repair_warnings)

        try:
            validated_fm = validate_frontmatter(repaired_fm, doc_type)
        except PydanticValidationError as e:
            for error in e.errors():
                field = ".".join(str(loc) for loc in error["loc"])
                warnings.append(f"Validation error for '{field}': {error['msg']}")
            validated_fm = None
    else:
        repaired_fm = fm_data
        validated_fm = None

    # Build document
    clean_body = remove_dataview(body)
    doc = Document(
        id=str(relative_path.with_suffix("")),
        path=relative_path,
        doc_type=doc_type,
        title=extract_title(clean_body, path),
        content=clean_body,
        raw_content=raw_content,
        frontmatter=validated_fm,
        frontmatter_raw=repaired_fm,
        links=extract_links(clean_body),
        sections=extract_sections(clean_body),
        token_count=count_tokens(clean_body),
        file_mtime=datetime.fromtimestamp(path.stat().st_mtime),
    )

    return doc, warnings
