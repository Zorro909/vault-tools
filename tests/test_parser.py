"""Tests for the parser module."""

from datetime import date, time
from pathlib import Path

import pytest

from vault_tools.lib.parser import (
    count_tokens,
    detect_doc_type,
    extract_body,
    extract_frontmatter,
    extract_links,
    extract_sections,
    extract_title,
    parse_file,
    remove_dataview,
    repair_frontmatter,
    validate_and_repair_file,
)
from vault_tools.models.frontmatter import (
    DailyNoteFrontmatter,
    EreignisFrontmatter,
    GeschehnisFrontmatter,
    TodoFrontmatter,
    TodoPrioritaet,
    TodoStatus,
)


class TestExtractFrontmatter:
    """Tests for extract_frontmatter function."""

    def test_extract_simple_frontmatter(self) -> None:
        """Test extracting simple frontmatter."""
        content = """\
---
status: offen
prioritaet: hoch
---

# Title

Body content.
"""
        fm, body = extract_frontmatter(content)
        assert fm["status"] == "offen"
        assert fm["prioritaet"] == "hoch"
        assert "# Title" in body
        assert "Body content." in body

    def test_extract_empty_frontmatter(self) -> None:
        """Test extracting empty frontmatter."""
        content = """\
---
---

# Title
"""
        fm, body = extract_frontmatter(content)
        assert fm == {}
        assert "# Title" in body

    def test_extract_no_frontmatter(self) -> None:
        """Test content without frontmatter."""
        content = "# Title\n\nBody content."
        fm, body = extract_frontmatter(content)
        assert fm == {}
        assert body == content


class TestExtractBody:
    """Tests for extract_body function."""

    def test_extract_body_with_frontmatter(self) -> None:
        """Test extracting body from content with frontmatter."""
        content = """\
---
key: value
---

# Title

Body.
"""
        body = extract_body(content)
        assert "---" not in body
        assert "key: value" not in body
        assert "# Title" in body


class TestExtractLinks:
    """Tests for extract_links function."""

    def test_extract_simple_links(self) -> None:
        """Test extracting simple wikilinks."""
        content = "See [[todos/aufgabe]] and [[ereignisse/meeting]]."
        links = extract_links(content)
        assert "todos/aufgabe" in links
        assert "ereignisse/meeting" in links
        assert len(links) == 2

    def test_extract_links_with_aliases(self) -> None:
        """Test extracting links with display aliases."""
        content = "Check [[todos/aufgabe|My Task]] for details."
        links = extract_links(content)
        assert "todos/aufgabe" in links
        assert len(links) == 1

    def test_extract_duplicate_links(self) -> None:
        """Test that duplicate links are deduplicated."""
        content = "Link [[todos/a]] and again [[todos/a]]."
        links = extract_links(content)
        assert len(links) == 1
        assert links[0] == "todos/a"


class TestExtractSections:
    """Tests for extract_sections function."""

    def test_extract_sections(self) -> None:
        """Test extracting sections from markdown."""
        content = """\
# Main Title

Intro text.

## Section One

Content one.

## Section Two

Content two.

### Subsection

Sub content.
"""
        sections = extract_sections(content)
        assert len(sections) == 4

        assert sections[0].heading == "Main Title"
        assert sections[0].level == 1
        assert "Intro text" in sections[0].content

        assert sections[1].heading == "Section One"
        assert sections[1].level == 2

        assert sections[2].heading == "Section Two"
        assert sections[2].level == 2

        assert sections[3].heading == "Subsection"
        assert sections[3].level == 3


class TestRemoveDataview:
    """Tests for remove_dataview function."""

    def test_remove_dataview_block(self) -> None:
        """Test removing dataview code blocks."""
        content = """\
# Title

Some content.

```dataview
TABLE status, prioritaet
FROM "todos"
```

More content.
"""
        cleaned = remove_dataview(content)
        assert "```dataview" not in cleaned
        assert "TABLE status" not in cleaned
        assert "Some content." in cleaned
        assert "More content." in cleaned

    def test_remove_dataview_inline(self) -> None:
        """Test removing inline dataview queries."""
        content = "Count: `=length(dv.pages())` items."
        cleaned = remove_dataview(content)
        assert "`=" not in cleaned
        assert "Count:" in cleaned
        assert "items." in cleaned

    def test_no_dataview(self) -> None:
        """Test content without dataview."""
        content = "# Title\n\nRegular content."
        cleaned = remove_dataview(content)
        assert cleaned == content


class TestCountTokens:
    """Tests for count_tokens function."""

    def test_count_tokens_short(self) -> None:
        """Test token counting for short text."""
        # 20 characters / 4 = 5 tokens
        text = "Hello World Testing!"
        count = count_tokens(text)
        assert count == 5

    def test_count_tokens_empty(self) -> None:
        """Test token counting for empty text."""
        assert count_tokens("") == 0


class TestExtractTitle:
    """Tests for extract_title function."""

    def test_extract_title_from_h1(self) -> None:
        """Test extracting title from H1 heading."""
        content = "# My Document\n\nBody text."
        path = Path("test.md")
        title = extract_title(content, path)
        assert title == "My Document"

    def test_extract_title_from_filename(self) -> None:
        """Test fallback to filename when no H1."""
        content = "## Section\n\nBody text."
        path = Path("my-document.md")
        title = extract_title(content, path)
        assert title == "My Document"


class TestDetectDocType:
    """Tests for detect_doc_type function."""

    def test_detect_todo(self) -> None:
        """Test detecting todo document type."""
        path = Path("todos/aufgabe.md")
        assert detect_doc_type(path) == "todo"

    def test_detect_ereignis(self) -> None:
        """Test detecting ereignis document type."""
        path = Path("ereignisse/2026-01-17-meeting.md")
        assert detect_doc_type(path) == "ereignis"

    def test_detect_geschehnis(self) -> None:
        """Test detecting geschehnis document type."""
        path = Path("geschehnisse/2026-01-16-projekt.md")
        assert detect_doc_type(path) == "geschehnis"

    def test_detect_daily_note(self) -> None:
        """Test detecting daily note document type."""
        path = Path("taegliche-notizen/2026-01-17.md")
        assert detect_doc_type(path) == "taegliche-notiz"


class TestRepairFrontmatter:
    """Tests for repair_frontmatter function."""

    def test_repair_german_date_format(self) -> None:
        """Test repairing German date format."""
        fm = {"datum": "17.01.2026"}
        repaired, warnings = repair_frontmatter(fm, "geschehnis")
        assert repaired["datum"] == "2026-01-17"
        assert len(warnings) == 1
        assert "corrected" in warnings[0].lower()

    def test_repair_status_english(self) -> None:
        """Test repairing English status values."""
        fm = {"status": "done", "prioritaet": "hoch"}
        repaired, warnings = repair_frontmatter(fm, "todo")
        assert repaired["status"] == "erledigt"

    def test_repair_priority_english(self) -> None:
        """Test repairing English priority values."""
        fm = {"status": "offen", "prioritaet": "high"}
        repaired, warnings = repair_frontmatter(fm, "todo")
        assert repaired["prioritaet"] == "hoch"

    def test_repair_adds_defaults(self) -> None:
        """Test that defaults are added for todo."""
        fm: dict[str, object] = {}
        repaired, warnings = repair_frontmatter(fm, "todo")
        assert repaired["status"] == "offen"
        assert repaired["prioritaet"] == "mittel"


class TestParseFile:
    """Tests for parse_file function with fixture vault."""

    def test_parse_todo(self, vault_path: Path) -> None:
        """Test parsing a todo file."""
        todo_path = vault_path / "todos" / "steuererklaerung.md"
        doc = parse_file(todo_path, vault_path)

        assert doc.doc_type == "todo"
        assert doc.title == "Steuererklaerung"
        assert doc.has_frontmatter
        assert isinstance(doc.frontmatter, TodoFrontmatter)
        assert doc.frontmatter.status == TodoStatus.OFFEN
        assert doc.frontmatter.prioritaet == TodoPrioritaet.HOCH
        assert doc.frontmatter.faellig == date(2026, 2, 28)
        assert "geschehnisse/2026-01-16-projekt" in doc.links

    def test_parse_ereignis(self, vault_path: Path) -> None:
        """Test parsing an ereignis file."""
        path = vault_path / "ereignisse" / "2026-01-20-zahnarzt.md"
        doc = parse_file(path, vault_path)

        assert doc.doc_type == "ereignis"
        assert doc.title == "Zahnarzt"
        assert isinstance(doc.frontmatter, EreignisFrontmatter)
        assert doc.frontmatter.datum == date(2026, 1, 20)
        assert doc.frontmatter.uhrzeit == time(14, 30)
        assert doc.frontmatter.ort == "Praxis Dr. Mueller"

    def test_parse_geschehnis(self, vault_path: Path) -> None:
        """Test parsing a geschehnis file."""
        path = vault_path / "geschehnisse" / "2026-01-16-projekt.md"
        doc = parse_file(path, vault_path)

        assert doc.doc_type == "geschehnis"
        assert isinstance(doc.frontmatter, GeschehnisFrontmatter)
        assert doc.frontmatter.datum == date(2026, 1, 16)
        assert doc.frontmatter.kategorie == "Arbeit"

    def test_parse_daily_note(self, vault_path: Path) -> None:
        """Test parsing a daily note file."""
        path = vault_path / "taegliche-notizen" / "2026-01-17.md"
        doc = parse_file(path, vault_path)

        assert doc.doc_type == "taegliche-notiz"
        assert isinstance(doc.frontmatter, DailyNoteFrontmatter)
        assert doc.frontmatter.datum == date(2026, 1, 17)
        assert doc.frontmatter.stimmung == 4
        assert doc.frontmatter.gewohnheiten.sport is True
        assert doc.frontmatter.gewohnheiten.lesen is False

    def test_parse_removes_dataview(self, vault_path: Path) -> None:
        """Test that dataview blocks are removed from content."""
        path = vault_path / "taegliche-notizen" / "2026-01-17.md"
        doc = parse_file(path, vault_path)

        assert "```dataview" not in doc.content
        assert "TABLE status" not in doc.content

    def test_parse_extracts_links(self, vault_path: Path) -> None:
        """Test that wikilinks are extracted."""
        path = vault_path / "taegliche-notizen" / "2026-01-17.md"
        doc = parse_file(path, vault_path)

        assert "todos/steuererklaerung" in doc.links
        assert "ereignisse/2026-01-17-meeting" in doc.links

    def test_parse_with_auto_repair(self, vault_path: Path) -> None:
        """Test parsing file with auto-repair."""
        path = vault_path / "todos" / "todo-mit-falschen-formaten.md"
        doc = parse_file(path, vault_path)

        # Should have repaired the status and priority
        assert isinstance(doc.frontmatter, TodoFrontmatter)
        assert doc.frontmatter.status == TodoStatus.ERLEDIGT  # "done" -> "erledigt"
        assert doc.frontmatter.prioritaet == TodoPrioritaet.HOCH  # "high" -> "hoch"
        assert doc.frontmatter.faellig == date(2026, 1, 20)  # German date repaired

    def test_parse_file_not_found(self, vault_path: Path) -> None:
        """Test parsing non-existent file."""
        path = vault_path / "nonexistent.md"
        with pytest.raises(FileNotFoundError):
            parse_file(path, vault_path)


class TestValidateAndRepairFile:
    """Tests for validate_and_repair_file function."""

    def test_validate_collects_warnings(self, vault_path: Path) -> None:
        """Test that validation collects repair warnings."""
        path = vault_path / "todos" / "todo-mit-falschen-formaten.md"
        doc, warnings = validate_and_repair_file(path, vault_path)

        assert len(warnings) > 0
        assert doc.has_frontmatter


class TestFrontmatterModels:
    """Tests for frontmatter Pydantic models."""

    def test_todo_status_enum(self) -> None:
        """Test TodoStatus enum values."""
        assert TodoStatus.OFFEN.value == "offen"
        assert TodoStatus.ERLEDIGT.value == "erledigt"

    def test_todo_prioritaet_enum(self) -> None:
        """Test TodoPrioritaet enum values."""
        assert TodoPrioritaet.NIEDRIG.value == "niedrig"
        assert TodoPrioritaet.MITTEL.value == "mittel"
        assert TodoPrioritaet.HOCH.value == "hoch"

    def test_todo_prioritaet_from_string(self) -> None:
        """Test TodoPrioritaet.from_string conversion."""
        assert TodoPrioritaet.from_string("low") == TodoPrioritaet.NIEDRIG
        assert TodoPrioritaet.from_string("high") == TodoPrioritaet.HOCH
        assert TodoPrioritaet.from_string("1") == TodoPrioritaet.NIEDRIG

    def test_todo_frontmatter_validation(self) -> None:
        """Test TodoFrontmatter validation."""
        fm = TodoFrontmatter(
            status=TodoStatus.OFFEN,
            prioritaet=TodoPrioritaet.HOCH,
            faellig=date(2026, 2, 28),
        )
        assert fm.status == TodoStatus.OFFEN
        assert fm.prioritaet == TodoPrioritaet.HOCH

    def test_todo_frontmatter_date_parsing(self) -> None:
        """Test that dates are parsed from strings."""
        fm = TodoFrontmatter(
            status="offen",  # type: ignore
            prioritaet="hoch",  # type: ignore
            faellig="2026-02-28",  # type: ignore
        )
        assert fm.faellig == date(2026, 2, 28)

    def test_ereignis_frontmatter_time_parsing(self) -> None:
        """Test that time is parsed from string."""
        fm = EreignisFrontmatter(
            datum="2026-01-20",  # type: ignore
            uhrzeit="14:30",  # type: ignore
        )
        assert fm.uhrzeit == time(14, 30)

    def test_ereignis_frontmatter_empty_time(self) -> None:
        """Test that empty uhrzeit is valid and results in None."""
        fm = EreignisFrontmatter(
            datum="2026-01-20",  # type: ignore
            uhrzeit="",  # type: ignore
        )
        assert fm.uhrzeit is None

    def test_ereignis_frontmatter_no_time(self) -> None:
        """Test that missing uhrzeit is valid."""
        fm = EreignisFrontmatter(
            datum="2026-01-20",  # type: ignore
        )
        assert fm.uhrzeit is None

    def test_daily_note_gewohnheiten(self) -> None:
        """Test DailyNoteFrontmatter with gewohnheiten."""
        fm = DailyNoteFrontmatter(
            datum=date(2026, 1, 17),
            gewohnheiten={"sport": True, "lesen": False},  # type: ignore
        )
        assert fm.gewohnheiten.sport is True
        assert fm.gewohnheiten.lesen is False
        assert fm.gewohnheiten.meditation is False  # default
