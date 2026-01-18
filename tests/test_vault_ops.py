"""Tests for vault_ops module."""

from __future__ import annotations

from datetime import date, time, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from vault_tools.lib.config import Settings, VaultConfig, VaultFolders
from vault_tools.lib.exceptions import DocumentNotFoundError
from vault_tools.lib.vault_ops import (
    archive_file,
    complete_todo,
    create_ereignis,
    create_geschehnis,
    create_todo,
    get_frontmatter,
    get_or_create_daily_note,
    get_unique_path,
    list_todos,
    parse_relative_date,
    parse_time_strict,
    reopen_todo,
    slugify,
    update_frontmatter,
)
from vault_tools.models.frontmatter import TodoPrioritaet, TodoStatus


class TestSlugify:
    """Tests for slugify function."""

    def test_umlauts_replaced(self) -> None:
        """Test that German umlauts are replaced correctly."""
        assert slugify("Übung") == "uebung"
        assert slugify("Ärzte") == "aerzte"
        assert slugify("Öffentlich") == "oeffentlich"
        assert slugify("Größe") == "groesse"

    def test_spaces_to_hyphens(self) -> None:
        """Test that spaces become hyphens."""
        assert slugify("Hello World") == "hello-world"
        assert slugify("  Multiple   Spaces  ") == "multiple-spaces"

    def test_lowercase(self) -> None:
        """Test that result is lowercase."""
        assert slugify("UPPERCASE") == "uppercase"
        assert slugify("MixedCase") == "mixedcase"

    def test_numbers_preserved(self) -> None:
        """Test that numbers are preserved."""
        assert slugify("2026 Steuer") == "2026-steuer"
        assert slugify("Test123") == "test123"

    def test_underscores_preserved(self) -> None:
        """Test that underscores are preserved."""
        assert slugify("test_file") == "test_file"
        assert slugify("my_test_file") == "my_test_file"

    def test_special_chars_removed(self) -> None:
        """Test that special characters are removed."""
        assert slugify("Test!@#$%") == "test"
        assert slugify("Hello, World!") == "hello-world"

    def test_complex_german_text(self) -> None:
        """Test complex German text with multiple umlauts."""
        assert slugify("Größte Übung für Ärzte") == "groesste-uebung-fuer-aerzte"


class TestParseRelativeDate:
    """Tests for parse_relative_date function."""

    def test_today(self) -> None:
        """Test 'today' keyword."""
        assert parse_relative_date("today") == date.today()
        assert parse_relative_date("heute") == date.today()

    def test_tomorrow(self) -> None:
        """Test 'tomorrow' keyword."""
        expected = date.today() + timedelta(days=1)
        assert parse_relative_date("tomorrow") == expected
        assert parse_relative_date("morgen") == expected

    def test_yesterday(self) -> None:
        """Test 'yesterday' keyword."""
        expected = date.today() - timedelta(days=1)
        assert parse_relative_date("yesterday") == expected
        assert parse_relative_date("gestern") == expected

    def test_plus_days(self) -> None:
        """Test +Nd format."""
        expected = date.today() + timedelta(days=7)
        assert parse_relative_date("+7d") == expected

    def test_minus_days(self) -> None:
        """Test -Nd format."""
        expected = date.today() - timedelta(days=3)
        assert parse_relative_date("-3d") == expected

    def test_plus_weeks(self) -> None:
        """Test +Nw format."""
        expected = date.today() + timedelta(weeks=2)
        assert parse_relative_date("+2w") == expected

    def test_minus_weeks(self) -> None:
        """Test -Nw format."""
        expected = date.today() - timedelta(weeks=1)
        assert parse_relative_date("-1w") == expected

    def test_plus_months(self) -> None:
        """Test +Nm format (approximated as 30 days)."""
        expected = date.today() + timedelta(days=30)
        assert parse_relative_date("+1m") == expected

    def test_iso_format(self) -> None:
        """Test YYYY-MM-DD format."""
        assert parse_relative_date("2026-01-18") == date(2026, 1, 18)

    def test_german_format(self) -> None:
        """Test DD.MM.YYYY format."""
        assert parse_relative_date("18.01.2026") == date(2026, 1, 18)

    def test_invalid_format(self) -> None:
        """Test invalid format raises ValueError."""
        with pytest.raises(ValueError, match="Unbekanntes Datumsformat"):
            parse_relative_date("invalid")


class TestParseTimeStrict:
    """Tests for parse_time_strict function."""

    def test_valid_time(self) -> None:
        """Test valid HH:MM format."""
        assert parse_time_strict("14:30") == time(14, 30)
        assert parse_time_strict("09:00") == time(9, 0)
        assert parse_time_strict("0:00") == time(0, 0)
        assert parse_time_strict("23:59") == time(23, 59)

    def test_invalid_format(self) -> None:
        """Test invalid format raises ValueError."""
        with pytest.raises(ValueError, match="Ungültiges Zeitformat"):
            parse_time_strict("14:30:00")

        with pytest.raises(ValueError, match="Ungültiges Zeitformat"):
            parse_time_strict("2:30 PM")

    def test_invalid_hour(self) -> None:
        """Test invalid hour raises ValueError."""
        with pytest.raises(ValueError, match="Ungültige Stunde"):
            parse_time_strict("25:00")

    def test_invalid_minute(self) -> None:
        """Test invalid minute raises ValueError."""
        with pytest.raises(ValueError, match="Ungültige Minute"):
            parse_time_strict("14:60")


class TestGetUniquePath:
    """Tests for get_unique_path function."""

    def test_path_not_exists(self, tmp_path: Path) -> None:
        """Test returns same path if it doesn't exist."""
        path = tmp_path / "test.md"
        assert get_unique_path(path) == path

    def test_path_exists_adds_suffix(self, tmp_path: Path) -> None:
        """Test adds numeric suffix if path exists."""
        path = tmp_path / "test.md"
        path.touch()

        result = get_unique_path(path)
        assert result == tmp_path / "test-2.md"

    def test_multiple_existing(self, tmp_path: Path) -> None:
        """Test increments suffix for multiple existing files."""
        (tmp_path / "test.md").touch()
        (tmp_path / "test-2.md").touch()
        (tmp_path / "test-3.md").touch()

        result = get_unique_path(tmp_path / "test.md")
        assert result == tmp_path / "test-4.md"


@pytest.fixture
def mock_settings(tmp_path: Path) -> Settings:
    """Create mock settings with temporary vault path."""
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    # Create folder structure
    folders = VaultFolders(
        todos="todos",
        ereignisse="ereignisse",
        geschehnisse="geschehnisse",
        daily="taegliche-notizen",
        templates="vorlagen",
        archive="_archiv",
    )

    vault_config = VaultConfig(
        path=vault_path,
        folders=folders,
        exclude=["uebersichten", "vorlagen"],
    )

    # Create minimal Settings mock
    settings = Settings.model_construct(
        vault=vault_config,
        database=None,
        embedding=None,
        index=None,
        search=None,
        morning=None,
    )

    return settings


class TestCreateTodo:
    """Tests for create_todo function."""

    def test_creates_file(self, mock_settings: Settings) -> None:
        """Test that todo file is created."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test Todo", settings=mock_settings)

        assert path.exists()
        assert path.suffix == ".md"
        assert path.parent.name == "todos"

    def test_correct_frontmatter(self, mock_settings: Settings) -> None:
        """Test that frontmatter is correct."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(
                title="Important Task",
                prioritaet=TodoPrioritaet.HOCH,
                faellig=date(2026, 2, 1),
                settings=mock_settings,
            )

        content = path.read_text()
        assert "status: offen" in content
        assert "prioritaet: hoch" in content
        assert "faellig: 2026-02-01" in content

    def test_slugified_filename(self, mock_settings: Settings) -> None:
        """Test that filename is slugified."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Übung für Ärzte", settings=mock_settings)

        assert path.name == "uebung-fuer-aerzte.md"

    def test_duplicate_handling(self, mock_settings: Settings) -> None:
        """Test duplicate filename handling."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path1 = create_todo(title="Test", settings=mock_settings)
            path2 = create_todo(title="Test", settings=mock_settings)

        assert path1.name == "test.md"
        assert path2.name == "test-2.md"


class TestCreateEreignis:
    """Tests for create_ereignis function."""

    def test_creates_file_with_date_prefix(self, mock_settings: Settings) -> None:
        """Test ereignis has date prefix in filename."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_ereignis(
                title="Meeting",
                datum=date(2026, 1, 20),
                settings=mock_settings,
            )

        assert path.exists()
        assert path.name.startswith("2026-01-20-")
        assert "meeting" in path.name

    def test_with_time_and_location(self, mock_settings: Settings) -> None:
        """Test ereignis with optional fields."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_ereignis(
                title="Zahnarzt",
                datum=date(2026, 1, 20),
                uhrzeit=time(14, 30),
                ort="Praxis",
                settings=mock_settings,
            )

        content = path.read_text()
        assert 'uhrzeit: "14:30"' in content
        assert "ort: Praxis" in content


class TestCreateGeschehnis:
    """Tests for create_geschehnis function."""

    def test_creates_file_with_date_prefix(self, mock_settings: Settings) -> None:
        """Test geschehnis has date prefix in filename."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_geschehnis(
                title="Projekt fertig",
                kategorie="Arbeit",
                datum=date(2026, 1, 18),
                settings=mock_settings,
            )

        assert path.exists()
        assert path.name == "2026-01-18-projekt-fertig.md"

    def test_correct_frontmatter(self, mock_settings: Settings) -> None:
        """Test geschehnis frontmatter."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_geschehnis(
                title="Test",
                kategorie="Privat",
                datum=date(2026, 1, 18),
                settings=mock_settings,
            )

        content = path.read_text()
        assert "kategorie: Privat" in content
        assert "datum: 2026-01-18" in content


class TestGetOrCreateDailyNote:
    """Tests for get_or_create_daily_note function."""

    def test_creates_new_note(self, mock_settings: Settings) -> None:
        """Test creating new daily note."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = get_or_create_daily_note(datum=date(2026, 1, 18), settings=mock_settings)

        assert path.exists()
        assert path.name == "2026-01-18.md"

        content = path.read_text()
        assert "wochentag: Sonntag" in content

    def test_returns_existing_note(self, mock_settings: Settings) -> None:
        """Test returns existing note without modification."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path1 = get_or_create_daily_note(datum=date(2026, 1, 18), settings=mock_settings)

            # Modify the file
            original_content = path1.read_text()
            path1.write_text(original_content + "\n\nCustom content")

            path2 = get_or_create_daily_note(datum=date(2026, 1, 18), settings=mock_settings)

        assert path1 == path2
        assert "Custom content" in path2.read_text()


class TestCompleteTodo:
    """Tests for complete_todo function."""

    def test_changes_status(self, mock_settings: Settings) -> None:
        """Test that status changes to erledigt."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)
            complete_todo(path, sync_index=False, settings=mock_settings)

        content = path.read_text()
        assert "status: erledigt" in content

    def test_adds_erledigt_date(self, mock_settings: Settings) -> None:
        """Test that erledigt date is added."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)
            complete_todo(path, sync_index=False, settings=mock_settings)

        content = path.read_text()
        today = date.today().strftime("%Y-%m-%d")
        assert f"erledigt: '{today}'" in content or f"erledigt: {today}" in content

    def test_file_not_found(self, mock_settings: Settings) -> None:
        """Test error when file doesn't exist."""
        with (
            patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings),
            pytest.raises(DocumentNotFoundError),
        ):
            complete_todo("nonexistent.md", sync_index=False, settings=mock_settings)


class TestReopenTodo:
    """Tests for reopen_todo function."""

    def test_changes_status_back(self, mock_settings: Settings) -> None:
        """Test that status changes back to offen."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)
            complete_todo(path, sync_index=False, settings=mock_settings)
            reopen_todo(path, sync_index=False, settings=mock_settings)

        content = path.read_text()
        assert "status: offen" in content

    def test_removes_erledigt_date(self, mock_settings: Settings) -> None:
        """Test that erledigt date is removed."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)
            complete_todo(path, sync_index=False, settings=mock_settings)
            reopen_todo(path, sync_index=False, settings=mock_settings)

        content = path.read_text()
        assert "erledigt:" not in content


class TestArchiveFile:
    """Tests for archive_file function."""

    def test_moves_to_archive(self, mock_settings: Settings) -> None:
        """Test that file is moved to archive."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)
            original_path = path

            archive_path = archive_file(path, settings=mock_settings)

        assert not original_path.exists()
        assert archive_path.exists()
        assert "_archiv" in str(archive_path)

    def test_preserves_folder_structure(self, mock_settings: Settings) -> None:
        """Test that folder structure is preserved in archive."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)
            archive_path = archive_file(path, settings=mock_settings)

        # Should be in _archiv/todos/
        assert archive_path.parent.name == "todos"
        assert archive_path.parent.parent.name == "_archiv"

    def test_file_not_found(self, mock_settings: Settings) -> None:
        """Test error when file doesn't exist."""
        with (
            patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings),
            pytest.raises(DocumentNotFoundError),
        ):
            archive_file("nonexistent.md", settings=mock_settings)


class TestGetFrontmatter:
    """Tests for get_frontmatter function."""

    def test_returns_frontmatter(self, mock_settings: Settings) -> None:
        """Test that frontmatter is returned correctly."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(
                title="Test",
                prioritaet=TodoPrioritaet.HOCH,
                settings=mock_settings,
            )
            fm = get_frontmatter(path, settings=mock_settings)

        assert fm["status"] == "offen"
        assert fm["prioritaet"] == "hoch"


class TestUpdateFrontmatter:
    """Tests for update_frontmatter function."""

    def test_updates_single_field(self, mock_settings: Settings) -> None:
        """Test updating a single field."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)
            update_frontmatter(
                path,
                {"prioritaet": "hoch"},
                settings=mock_settings,
            )

        content = path.read_text()
        assert "prioritaet: hoch" in content

    def test_preserves_content(self, mock_settings: Settings) -> None:
        """Test that body content is preserved."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            path = create_todo(title="Test", settings=mock_settings)

            # Add custom content
            content = path.read_text()
            path.write_text(content + "\n\nCustom body content")

            update_frontmatter(
                path,
                {"prioritaet": "hoch"},
                settings=mock_settings,
            )

        content = path.read_text()
        assert "Custom body content" in content


class TestListTodos:
    """Tests for list_todos function."""

    def test_list_all(self, mock_settings: Settings) -> None:
        """Test listing all todos."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            create_todo(title="Todo 1", settings=mock_settings)
            create_todo(title="Todo 2", settings=mock_settings)
            create_todo(title="Todo 3", settings=mock_settings)

            docs, total = list_todos(settings=mock_settings)

        assert total == 3
        assert len(docs) == 3

    def test_filter_by_status(self, mock_settings: Settings) -> None:
        """Test filtering by status."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            create_todo(title="Open Todo", settings=mock_settings)
            done_path = create_todo(title="Done Todo", settings=mock_settings)
            complete_todo(done_path, sync_index=False, settings=mock_settings)

            open_docs, open_total = list_todos(status=TodoStatus.OFFEN, settings=mock_settings)
            done_docs, done_total = list_todos(status=TodoStatus.ERLEDIGT, settings=mock_settings)

        assert open_total == 1
        assert done_total == 1

    def test_filter_by_priority(self, mock_settings: Settings) -> None:
        """Test filtering by priority."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            create_todo(title="High", prioritaet=TodoPrioritaet.HOCH, settings=mock_settings)
            create_todo(title="Low", prioritaet=TodoPrioritaet.NIEDRIG, settings=mock_settings)

            high_docs, high_total = list_todos(
                prioritaet=TodoPrioritaet.HOCH, settings=mock_settings
            )

        assert high_total == 1
        assert high_docs[0].title == "High"

    def test_pagination(self, mock_settings: Settings) -> None:
        """Test pagination with limit and offset."""
        with patch("vault_tools.lib.vault_ops.get_settings", return_value=mock_settings):
            for i in range(5):
                create_todo(title=f"Todo {i}", settings=mock_settings)

            docs, total = list_todos(limit=2, offset=0, settings=mock_settings)

        assert total == 5
        assert len(docs) == 2
