"""Pydantic models for frontmatter validation per document type."""

from __future__ import annotations

from datetime import date, time
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TodoStatus(str, Enum):
    """Status values for todo items."""

    OFFEN = "offen"
    ERLEDIGT = "erledigt"


class TodoPrioritaet(str, Enum):
    """Priority values for todo items."""

    NIEDRIG = "niedrig"
    MITTEL = "mittel"
    HOCH = "hoch"

    @classmethod
    def from_string(cls, value: str) -> TodoPrioritaet:
        """Convert string to enum with normalization."""
        normalized = value.lower().strip()
        # Handle common aliases
        aliases: dict[str, TodoPrioritaet] = {
            "low": cls.NIEDRIG,
            "medium": cls.MITTEL,
            "high": cls.HOCH,
            "1": cls.NIEDRIG,
            "2": cls.MITTEL,
            "3": cls.HOCH,
        }
        if normalized in aliases:
            return aliases[normalized]
        return cls(normalized)


class BaseFrontmatter(BaseModel):
    """Base class for all frontmatter schemas."""

    model_config = ConfigDict(
        extra="allow",  # Allow extra fields for flexibility
        str_strip_whitespace=True,
    )


class TodoFrontmatter(BaseFrontmatter):
    """Frontmatter schema for todo items."""

    status: TodoStatus = TodoStatus.OFFEN
    prioritaet: TodoPrioritaet = TodoPrioritaet.MITTEL
    faellig: date | None = None
    erstellt: date | None = None
    erledigt: date | None = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, v: Any) -> TodoStatus | Any:
        """Normalize status values."""
        if isinstance(v, str):
            normalized = v.lower().strip()
            # Handle common aliases
            status_map: dict[str, str] = {
                "open": "offen",
                "done": "erledigt",
                "closed": "erledigt",
                "todo": "offen",
                "completed": "erledigt",
            }
            if normalized in status_map:
                return status_map[normalized]
            return normalized
        return v

    @field_validator("prioritaet", mode="before")
    @classmethod
    def normalize_prioritaet(cls, v: Any) -> TodoPrioritaet | Any:
        """Normalize priority values."""
        if isinstance(v, str):
            try:
                return TodoPrioritaet.from_string(v)
            except ValueError:
                pass
        return v

    @field_validator("faellig", "erstellt", "erledigt", mode="before")
    @classmethod
    def parse_date(cls, v: Any) -> date | None:
        """Parse date from various formats."""
        if v is None:
            return None
        if isinstance(v, date):
            return v
        if isinstance(v, str):
            return _parse_date_string(v)
        # For Any other type, let Pydantic handle the error
        raise ValueError(f"Cannot parse date from {type(v).__name__}")


class EreignisFrontmatter(BaseFrontmatter):
    """Frontmatter schema for ereignis (scheduled events)."""

    datum: date
    uhrzeit: Annotated[time | None, Field(alias="uhrzeit")] = None
    ort: str | None = None
    erstellt: date | None = None

    @field_validator("datum", "erstellt", mode="before")
    @classmethod
    def parse_date(cls, v: Any) -> date | None:
        """Parse date from various formats."""
        if v is None:
            return None
        if isinstance(v, date):
            return v
        if isinstance(v, str):
            return _parse_date_string(v)
        raise ValueError(f"Cannot parse date from {type(v).__name__}")

    @field_validator("uhrzeit", mode="before")
    @classmethod
    def parse_time(cls, v: Any) -> time | None:
        """Parse time from string."""
        if v is None:
            return None
        if isinstance(v, time):
            return v
        if isinstance(v, str):
            return _parse_time_string(v)
        raise ValueError(f"Cannot parse time from {type(v).__name__}")


class GeschehnisFrontmatter(BaseFrontmatter):
    """Frontmatter schema for geschehnis (documented events/occurrences)."""

    datum: date
    kategorie: str | None = None

    @field_validator("datum", mode="before")
    @classmethod
    def parse_date(cls, v: Any) -> date | None:
        """Parse date from various formats."""
        if v is None:
            return None
        if isinstance(v, date):
            return v
        if isinstance(v, str):
            return _parse_date_string(v)
        raise ValueError(f"Cannot parse date from {type(v).__name__}")


class Gewohnheiten(BaseModel):
    """Schema for daily habits tracking."""

    sport: bool = False
    lesen: bool = False
    meditation: bool = False
    wasser: bool = False

    model_config = ConfigDict(extra="allow")


class DailyNoteFrontmatter(BaseFrontmatter):
    """Frontmatter schema for daily notes."""

    datum: date
    wochentag: str | None = None
    stimmung: Annotated[int | None, Field(ge=1, le=5)] = None
    energie: Annotated[int | None, Field(ge=1, le=5)] = None
    gewohnheiten: Gewohnheiten = Field(default_factory=Gewohnheiten)

    @field_validator("datum", mode="before")
    @classmethod
    def parse_date(cls, v: Any) -> date | None:
        """Parse date from various formats."""
        if v is None:
            return None
        if isinstance(v, date):
            return v
        if isinstance(v, str):
            return _parse_date_string(v)
        raise ValueError(f"Cannot parse date from {type(v).__name__}")

    @field_validator("gewohnheiten", mode="before")
    @classmethod
    def parse_gewohnheiten(cls, v: Any) -> Gewohnheiten:
        """Parse gewohnheiten from dict."""
        if v is None:
            return Gewohnheiten()
        if isinstance(v, Gewohnheiten):
            return v
        if isinstance(v, dict):
            return Gewohnheiten(**v)
        raise ValueError(f"Cannot parse gewohnheiten from {type(v).__name__}")


def _parse_date_string(value: str) -> date:
    """
    Parse a date string in various formats.

    Supported formats:
    - ISO format: YYYY-MM-DD
    - German format: DD.MM.YYYY
    - US format: MM/DD/YYYY
    """
    import re

    value = value.strip()

    # ISO format: YYYY-MM-DD
    if re.match(r"^\d{4}-\d{2}-\d{2}$", value):
        parts = value.split("-")
        return date(int(parts[0]), int(parts[1]), int(parts[2]))

    # German format: DD.MM.YYYY
    if match := re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", value):
        day, month, year = match.groups()
        return date(int(year), int(month), int(day))

    # US format: MM/DD/YYYY
    if match := re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", value):
        month, day, year = match.groups()
        return date(int(year), int(month), int(day))

    # Fallback: try standard parsing
    from datetime import datetime as dt

    return dt.fromisoformat(value).date()


def _parse_time_string(value: str) -> time | None:
    """
    Parse a time string in various formats.

    Supported formats:
    - HH:MM
    - HH:MM:SS
    - Empty string (returns None)
    """
    import re

    value = value.strip()

    # Empty string is valid (no time specified)
    if not value:
        return None

    # HH:MM format
    if match := re.match(r"^(\d{1,2}):(\d{2})$", value):
        hour, minute = match.groups()
        return time(int(hour), int(minute))

    # HH:MM:SS format
    if match := re.match(r"^(\d{1,2}):(\d{2}):(\d{2})$", value):
        hour, minute, second = match.groups()
        return time(int(hour), int(minute), int(second))

    # Fallback: try standard parsing
    from datetime import datetime as dt

    return dt.strptime(value, "%H:%M:%S").time()


# Document type mapping
FRONTMATTER_SCHEMAS: dict[str, type[BaseFrontmatter]] = {
    "todo": TodoFrontmatter,
    "ereignis": EreignisFrontmatter,
    "geschehnis": GeschehnisFrontmatter,
    "taegliche-notiz": DailyNoteFrontmatter,
}


def get_frontmatter_schema(doc_type: str) -> type[BaseFrontmatter]:
    """
    Get the frontmatter schema for a document type.

    Args:
        doc_type: Document type (todo, ereignis, geschehnis, taegliche-notiz)

    Returns:
        The corresponding frontmatter schema class

    Raises:
        KeyError: If the document type is not recognized
    """
    return FRONTMATTER_SCHEMAS[doc_type]


def validate_frontmatter(data: dict[str, Any], doc_type: str) -> BaseFrontmatter:
    """
    Validate frontmatter data against the schema for a document type.

    Args:
        data: Raw frontmatter dictionary
        doc_type: Document type

    Returns:
        Validated frontmatter model

    Raises:
        pydantic.ValidationError: If validation fails
        KeyError: If the document type is not recognized
    """
    schema = get_frontmatter_schema(doc_type)
    return schema.model_validate(data)
