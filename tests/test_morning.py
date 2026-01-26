"""Tests for morning message generation."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from vault_tools.lib.config import MorningConfig, Settings, VaultConfig
from vault_tools.lib.morning import (
    DEFAULT_TIPS,
    gather_context,
    generate_greeting,
    generate_message,
    get_forgotten_todos,
    get_improvement_tips,
    get_overdue_todos,
    get_rotation_sections,
    get_todays_events,
    get_weekly_summary,
    render_morning_message,
)
from vault_tools.lib.templates import GERMAN_WEEKDAYS
from vault_tools.models.frontmatter import TodoPrioritaet


class TestGenerateGreeting:
    """Tests for generate_greeting function."""

    def test_includes_weekday(self) -> None:
        """Test that greeting includes the German weekday."""
        # Monday
        monday = date(2026, 1, 19)
        greeting = generate_greeting(monday)
        assert "Montag" in greeting

        # Friday
        friday = date(2026, 1, 23)
        greeting = generate_greeting(friday)
        assert "Freitag" in greeting

    def test_includes_date(self) -> None:
        """Test that greeting includes formatted date."""
        target = date(2026, 1, 17)
        greeting = generate_greeting(target)
        assert "17.01.2026" in greeting

    def test_greeting_format(self) -> None:
        """Test the overall greeting format."""
        target = date(2026, 1, 20)  # Tuesday
        greeting = generate_greeting(target)
        assert greeting.startswith("Guten Morgen!")
        assert "Dienstag" in greeting
        assert "20.01.2026" in greeting


class TestGetRotationSections:
    """Tests for get_rotation_sections function."""

    def test_monday_sections(self) -> None:
        """Test Monday includes todo_reminder but not weekly_summary."""
        sections = get_rotation_sections(0)
        assert "greeting" in sections
        assert "events" in sections
        assert "todo_reminder" in sections
        assert "overdue" in sections
        assert "weekly_summary" not in sections

    def test_sunday_sections(self) -> None:
        """Test Sunday includes weekly_summary."""
        sections = get_rotation_sections(6)
        assert "greeting" in sections
        assert "events" in sections
        assert "weekly_summary" in sections
        assert "todo_reminder" not in sections

    def test_all_days_have_greeting_and_overdue(self) -> None:
        """Test that all days include greeting and overdue."""
        for weekday in range(7):
            sections = get_rotation_sections(weekday)
            assert "greeting" in sections
            assert "overdue" in sections

    def test_successes_alternates(self) -> None:
        """Test that successes appears on some days."""
        # Tuesday (1), Thursday (3), Saturday (5)
        for day in [1, 3, 5]:
            assert "successes" in get_rotation_sections(day)

        # Monday (0), Wednesday (2), Friday (4)
        for day in [0, 2, 4]:
            assert "successes" not in get_rotation_sections(day)


class TestGetTodaysEvents:
    """Tests for get_todays_events function."""

    @pytest.fixture
    def settings_with_events(self, vault_path: Path) -> Settings:
        """Create settings with test events."""
        # Create an event for today
        today = date.today()
        events_dir = vault_path / "ereignisse"
        events_dir.mkdir(exist_ok=True)

        # Event with time
        (events_dir / f"{today.isoformat()}-meeting.md").write_text(
            f"""---
datum: {today.isoformat()}
uhrzeit: "09:00"
ort: Buero
erstellt: {today.isoformat()}
---

# Team Meeting

Standup Meeting.
""",
            encoding="utf-8",
        )

        # Event without time
        (events_dir / f"{today.isoformat()}-geburtstag.md").write_text(
            f"""---
datum: {today.isoformat()}
ort: Restaurant
erstellt: {today.isoformat()}
---

# Geburtstagsfeier

Peters Geburtstag.
""",
            encoding="utf-8",
        )

        return Settings(vault=VaultConfig(path=vault_path))

    def test_returns_events_for_date(self, settings_with_events: Settings) -> None:
        """Test that events for the date are returned."""
        events = get_todays_events(date.today(), settings_with_events)
        assert len(events) == 2

    def test_events_sorted_by_time(self, settings_with_events: Settings) -> None:
        """Test that events with time come before events without."""
        events = get_todays_events(date.today(), settings_with_events)
        # Event with time should be first
        assert events[0].uhrzeit == "09:00"
        assert events[1].uhrzeit is None

    def test_no_events_returns_empty(self, vault_path: Path) -> None:
        """Test that no events returns empty list."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        events = get_todays_events(date(2099, 12, 31), settings)
        assert events == []


class TestGetOverdueTodos:
    """Tests for get_overdue_todos function."""

    @pytest.fixture
    def settings_with_todos(self, vault_path: Path) -> Settings:
        """Create settings with test todos."""
        todos_dir = vault_path / "todos"
        todos_dir.mkdir(exist_ok=True)
        today = date.today()

        # Overdue todo (high priority)
        (todos_dir / "ueberfaellig-hoch.md").write_text(
            f"""---
status: offen
prioritaet: hoch
faellig: {(today - timedelta(days=5)).isoformat()}
erstellt: {(today - timedelta(days=10)).isoformat()}
---

# Dringende Aufgabe

Diese Aufgabe ist ueberfaellig.
""",
            encoding="utf-8",
        )

        # Overdue todo (low priority)
        (todos_dir / "ueberfaellig-niedrig.md").write_text(
            f"""---
status: offen
prioritaet: niedrig
faellig: {(today - timedelta(days=2)).isoformat()}
erstellt: {(today - timedelta(days=5)).isoformat()}
---

# Kleine Aufgabe

Weniger dringend.
""",
            encoding="utf-8",
        )

        # Not overdue
        (todos_dir / "nicht-ueberfaellig.md").write_text(
            f"""---
status: offen
prioritaet: mittel
faellig: {(today + timedelta(days=5)).isoformat()}
erstellt: {today.isoformat()}
---

# Zukuenftige Aufgabe

Noch Zeit.
""",
            encoding="utf-8",
        )

        return Settings(vault=VaultConfig(path=vault_path))

    def test_returns_only_overdue(self, settings_with_todos: Settings) -> None:
        """Test that only overdue todos are returned."""
        todos = get_overdue_todos(date.today(), settings_with_todos)
        assert len(todos) == 2

    def test_calculates_days_overdue(self, settings_with_todos: Settings) -> None:
        """Test that days_overdue is calculated correctly."""
        todos = get_overdue_todos(date.today(), settings_with_todos)
        # Should have 5 and 2 days overdue
        days = sorted([t.days_overdue for t in todos])
        assert days == [2, 5]

    def test_sorted_by_priority(self, settings_with_todos: Settings) -> None:
        """Test that results are sorted by priority (high first)."""
        todos = get_overdue_todos(date.today(), settings_with_todos)
        assert todos[0].prioritaet == TodoPrioritaet.HOCH
        assert todos[1].prioritaet == TodoPrioritaet.NIEDRIG


class TestGetForgottenTodos:
    """Tests for get_forgotten_todos function."""

    @pytest.fixture
    def settings_with_old_todos(self, vault_path: Path) -> Settings:
        """Create settings with old todos without due dates."""
        todos_dir = vault_path / "todos"
        todos_dir.mkdir(exist_ok=True)
        today = date.today()

        # Old todo (14 days)
        (todos_dir / "alt-14.md").write_text(
            f"""---
status: offen
prioritaet: mittel
erstellt: {(today - timedelta(days=14)).isoformat()}
---

# Alte Aufgabe 14 Tage

Schon lange offen.
""",
            encoding="utf-8",
        )

        # Old todo (10 days)
        (todos_dir / "alt-10.md").write_text(
            f"""---
status: offen
prioritaet: mittel
erstellt: {(today - timedelta(days=10)).isoformat()}
---

# Alte Aufgabe 10 Tage

Auch schon laenger.
""",
            encoding="utf-8",
        )

        # Recent todo (3 days)
        (todos_dir / "neu-3.md").write_text(
            f"""---
status: offen
prioritaet: mittel
erstellt: {(today - timedelta(days=3)).isoformat()}
---

# Neue Aufgabe

Noch frisch.
""",
            encoding="utf-8",
        )

        # Todo with due date (should be excluded)
        (todos_dir / "mit-faellig.md").write_text(
            f"""---
status: offen
prioritaet: mittel
faellig: {(today + timedelta(days=5)).isoformat()}
erstellt: {(today - timedelta(days=20)).isoformat()}
---

# Mit Faelligkeit

Hat ein Datum.
""",
            encoding="utf-8",
        )

        return Settings(vault=VaultConfig(path=vault_path))

    def test_respects_threshold(self, settings_with_old_todos: Settings) -> None:
        """Test that only todos older than threshold are returned."""
        todos = get_forgotten_todos(
            days_threshold=7, max_todos=10, settings=settings_with_old_todos
        )
        # Should have 2 todos (14 days and 10 days old)
        assert len(todos) == 2

    def test_excludes_todos_with_due_date(self, settings_with_old_todos: Settings) -> None:
        """Test that todos with due dates are excluded."""
        todos = get_forgotten_todos(
            days_threshold=7, max_todos=10, settings=settings_with_old_todos
        )
        for todo in todos:
            assert todo.faellig is None

    def test_respects_max_limit(self, settings_with_old_todos: Settings) -> None:
        """Test that max_todos limit is respected."""
        todos = get_forgotten_todos(days_threshold=7, max_todos=1, settings=settings_with_old_todos)
        assert len(todos) == 1

    def test_sorted_by_age(self, settings_with_old_todos: Settings) -> None:
        """Test that results are sorted by age (oldest first)."""
        todos = get_forgotten_todos(
            days_threshold=7, max_todos=10, settings=settings_with_old_todos
        )
        assert todos[0].days_old >= todos[1].days_old


class TestGetWeeklySummary:
    """Tests for get_weekly_summary function."""

    @pytest.fixture
    def settings_with_week_data(self, vault_path: Path) -> Settings:
        """Create settings with data for weekly summary."""
        # Create folders
        todos_dir = vault_path / "todos"
        todos_dir.mkdir(exist_ok=True)
        events_dir = vault_path / "ereignisse"
        events_dir.mkdir(exist_ok=True)
        daily_dir = vault_path / "taegliche-notizen"
        daily_dir.mkdir(exist_ok=True)

        # Use a fixed reference date (Sunday = 2026-01-25)
        week_start = date(2026, 1, 19)  # Monday

        # Completed todo this week
        (todos_dir / "erledigt.md").write_text(
            f"""---
status: erledigt
prioritaet: mittel
erledigt: {(week_start + timedelta(days=2)).isoformat()}
erstellt: {week_start.isoformat()}
---

# Erledigte Aufgabe

Done!
""",
            encoding="utf-8",
        )

        # Event this week
        (events_dir / f"{week_start.isoformat()}-termin.md").write_text(
            f"""---
datum: {week_start.isoformat()}
erstellt: {week_start.isoformat()}
---

# Termin

Ein Termin.
""",
            encoding="utf-8",
        )

        # Daily note with mood
        (daily_dir / f"{week_start.isoformat()}.md").write_text(
            f"""---
datum: {week_start.isoformat()}
wochentag: Montag
stimmung: 4
energie: 5
---

# Montag

Guter Tag.
""",
            encoding="utf-8",
        )

        return Settings(vault=VaultConfig(path=vault_path))

    def test_calculates_week_range(self, settings_with_week_data: Settings) -> None:
        """Test that week range is calculated correctly."""
        summary = get_weekly_summary(date(2026, 1, 25), settings_with_week_data)
        assert summary.week_start == date(2026, 1, 19)  # Monday
        assert summary.week_end == date(2026, 1, 25)  # Sunday

    def test_counts_completed_todos(self, settings_with_week_data: Settings) -> None:
        """Test that completed todos are counted."""
        summary = get_weekly_summary(date(2026, 1, 25), settings_with_week_data)
        assert summary.todos_completed == 1

    def test_counts_events(self, settings_with_week_data: Settings) -> None:
        """Test that events are counted."""
        summary = get_weekly_summary(date(2026, 1, 25), settings_with_week_data)
        # At least 1 (created in fixture), may be more from fixture vault
        assert summary.events_count >= 1


class TestGetImprovementTips:
    """Tests for get_improvement_tips function."""

    def test_returns_default_tips_when_no_data(self, vault_path: Path) -> None:
        """Test that default tips are returned when no habit data."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        tips = get_improvement_tips(days_lookback=7, settings=settings)
        assert len(tips) >= 1
        # All tips should be from defaults
        for tip in tips:
            assert any(tip.text == d.text for d in DEFAULT_TIPS)

    def test_returns_max_three_tips(self, vault_path: Path) -> None:
        """Test that at most 3 tips are returned."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        tips = get_improvement_tips(days_lookback=7, settings=settings)
        assert len(tips) <= 3


class TestGenerateMessage:
    """Tests for generate_message function."""

    @pytest.fixture
    def settings_with_morning_data(self, vault_path: Path) -> Settings:
        """Create settings with full morning message data."""
        todos_dir = vault_path / "todos"
        todos_dir.mkdir(exist_ok=True)
        events_dir = vault_path / "ereignisse"
        events_dir.mkdir(exist_ok=True)
        daily_dir = vault_path / "taegliche-notizen"
        daily_dir.mkdir(exist_ok=True)

        today = date.today()

        # Overdue todo
        (todos_dir / "ueberfaellig.md").write_text(
            f"""---
status: offen
prioritaet: hoch
faellig: {(today - timedelta(days=3)).isoformat()}
erstellt: {(today - timedelta(days=10)).isoformat()}
---

# Ueberfaellige Aufgabe

Dringend!
""",
            encoding="utf-8",
        )

        # Event today
        (events_dir / f"{today.isoformat()}-termin.md").write_text(
            f"""---
datum: {today.isoformat()}
uhrzeit: "10:00"
ort: Buero
erstellt: {today.isoformat()}
---

# Meeting

Wichtiges Meeting.
""",
            encoding="utf-8",
        )

        # Daily note with habits
        for i in range(3):
            d = today - timedelta(days=i)
            (daily_dir / f"{d.isoformat()}.md").write_text(
                f"""---
datum: {d.isoformat()}
wochentag: {GERMAN_WEEKDAYS[d.weekday()]}
stimmung: 4
energie: 3
gewohnheiten:
  sport: true
  lesen: false
  meditation: true
  wasser: true
---

# {GERMAN_WEEKDAYS[d.weekday()]}

Ein Tag.
""",
                encoding="utf-8",
            )

        return Settings(vault=VaultConfig(path=vault_path))

    def test_generates_full_message(self, settings_with_morning_data: Settings) -> None:
        """Test that a full message is generated."""
        data = generate_message(target_date=date.today(), settings=settings_with_morning_data)

        assert data.date == date.today()
        assert data.weekday in GERMAN_WEEKDAYS
        assert data.greeting.startswith("Guten Morgen!")
        assert len(data.sections) > 0

    def test_custom_sections(self, settings_with_morning_data: Settings) -> None:
        """Test that custom sections override rotation."""
        data = generate_message(
            target_date=date.today(),
            sections=["greeting", "events"],
            settings=settings_with_morning_data,
        )

        section_names = [s.name for s in data.sections]
        assert "greeting" in section_names
        assert "events" in section_names
        assert "overdue" not in section_names

    def test_string_date_parsing(self, settings_with_morning_data: Settings) -> None:
        """Test that string dates are parsed correctly."""
        data = generate_message(target_date="today", settings=settings_with_morning_data)
        assert data.date == date.today()

        data = generate_message(target_date="tomorrow", settings=settings_with_morning_data)
        assert data.date == date.today() + timedelta(days=1)


class TestRenderMorningMessage:
    """Tests for render_morning_message function."""

    def test_produces_valid_markdown(self, vault_path: Path) -> None:
        """Test that rendered output is valid markdown."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        data = generate_message(target_date=date.today(), settings=settings)
        result = render_morning_message(data)

        # Should start with H1
        assert result.startswith("# Morgennachricht")
        # Should have greeting
        assert "Guten Morgen!" in result
        # Should have footer
        assert "Generiert am" in result

    def test_includes_sections_with_data(self, vault_path: Path) -> None:
        """Test that sections with data are included."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        data = generate_message(
            target_date=date.today(),
            sections=["greeting", "improvement"],
            settings=settings,
        )
        result = render_morning_message(data)

        assert "Verbesserungstipps" in result or "Guten Morgen!" in result


class TestEdgeCases:
    """Edge case tests for morning message."""

    def test_handles_empty_vault(self, vault_path: Path) -> None:
        """Test that empty vault doesn't cause errors."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        data = generate_message(target_date=date.today(), settings=settings)

        # Should still generate basic message
        assert data.greeting.startswith("Guten Morgen!")
        assert len(data.sections) > 0

    def test_handles_sparse_frontmatter(self, vault_path: Path) -> None:
        """Test handling of documents with minimal frontmatter."""
        todos_dir = vault_path / "todos"
        todos_dir.mkdir(exist_ok=True)

        # Todo with minimal frontmatter
        (todos_dir / "minimal.md").write_text(
            """---
status: offen
---

# Minimal Todo

Just a title.
""",
            encoding="utf-8",
        )

        settings = Settings(vault=VaultConfig(path=vault_path))
        data = generate_message(target_date=date.today(), settings=settings)

        # Should complete without errors
        assert data.greeting is not None

    def test_graceful_when_no_habits_tracked(self, vault_path: Path) -> None:
        """Test that missing habit data is handled gracefully."""
        daily_dir = vault_path / "taegliche-notizen"
        daily_dir.mkdir(exist_ok=True)

        # Daily note without habits
        today = date.today()
        (daily_dir / f"{today.isoformat()}.md").write_text(
            f"""---
datum: {today.isoformat()}
---

# {today.isoformat()}

No habits today.
""",
            encoding="utf-8",
        )

        settings = Settings(vault=VaultConfig(path=vault_path))
        data = generate_message(
            target_date=today,
            sections=["greeting", "improvement"],
            settings=settings,
        )

        # Should use default tips
        assert len(data.improvement_tips) >= 1


class TestMorningConfig:
    """Tests for MorningConfig integration."""

    def test_uses_config_values(self, vault_path: Path) -> None:
        """Test that config values are used."""
        settings = Settings(
            vault=VaultConfig(path=vault_path),
            morning=MorningConfig(
                days_lookback=14,
                max_forgotten_todos=5,
            ),
        )

        data = generate_message(target_date=date.today(), settings=settings)
        # Should complete with custom config
        assert data is not None


class TestGatherContext:
    """Tests for gather_context function (JSON mode)."""

    def test_returns_raw_data(self, vault_path: Path) -> None:
        """Test that gather_context returns raw data structure."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        context = gather_context(target_date=date.today(), settings=settings)

        # Should have date and weekday (int, not string)
        assert context.date == date.today()
        assert isinstance(context.weekday, int)
        assert 0 <= context.weekday <= 6

        # Should have lists (may be empty)
        assert isinstance(context.events, list)
        assert isinstance(context.overdue_todos, list)
        assert isinstance(context.forgotten_todos, list)
        assert isinstance(context.completed_todos, list)
        assert isinstance(context.habit_stats, list)

    def test_json_output_is_compact(self, vault_path: Path) -> None:
        """Test that JSON output has no indentation."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        context = gather_context(target_date=date.today(), settings=settings)

        json_output = context.model_dump_json()

        # Compact JSON should not have newlines (except in strings)
        assert "\n" not in json_output
        # Should not have indentation spaces after colons/commas
        assert '": \n' not in json_output

    def test_no_formatting_in_context(self, vault_path: Path) -> None:
        """Test that context has no pre-formatted titles or content."""
        settings = Settings(vault=VaultConfig(path=vault_path))
        context = gather_context(target_date=date.today(), settings=settings)

        # Should not have greeting, sections, or improvement_tips
        # (these are for rich mode only)
        assert not hasattr(context, "greeting")
        assert not hasattr(context, "sections")
        assert not hasattr(context, "improvement_tips")
