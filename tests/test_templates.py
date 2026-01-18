"""Tests for templates module."""

from __future__ import annotations

from datetime import date, time

from vault_tools.lib.templates import (
    GERMAN_WEEKDAYS,
    format_date,
    format_date_german,
    format_time,
    get_weekday_german,
    render_daily_note,
    render_ereignis,
    render_geschehnis,
    render_todo,
)
from vault_tools.models.frontmatter import TodoPrioritaet


class TestFormatFunctions:
    """Tests for date/time formatting functions."""

    def test_format_date(self) -> None:
        """Test ISO date formatting."""
        d = date(2026, 1, 18)
        assert format_date(d) == "2026-01-18"

    def test_format_date_german(self) -> None:
        """Test German date formatting."""
        d = date(2026, 1, 18)
        assert format_date_german(d) == "18.01.2026"

    def test_format_time(self) -> None:
        """Test time formatting."""
        t = time(14, 30)
        assert format_time(t) == "14:30"

    def test_format_time_none(self) -> None:
        """Test time formatting with None."""
        assert format_time(None) == ""

    def test_get_weekday_german(self) -> None:
        """Test German weekday name."""
        # 2026-01-18 is a Sunday
        d = date(2026, 1, 18)
        assert get_weekday_german(d) == "Sonntag"

        # 2026-01-19 is a Monday
        d = date(2026, 1, 19)
        assert get_weekday_german(d) == "Montag"

    def test_german_weekdays_list(self) -> None:
        """Test that all German weekdays are defined."""
        assert len(GERMAN_WEEKDAYS) == 7
        assert GERMAN_WEEKDAYS[0] == "Montag"
        assert GERMAN_WEEKDAYS[6] == "Sonntag"


class TestRenderTodo:
    """Tests for todo template rendering."""

    def test_render_basic(self) -> None:
        """Test basic todo rendering."""
        content = render_todo(
            title="Test Todo",
            prioritaet=TodoPrioritaet.MITTEL,
            erstellt=date(2026, 1, 18),
        )

        assert "status: offen" in content
        assert "prioritaet: mittel" in content
        assert "erstellt: 2026-01-18" in content
        assert "# Test Todo" in content

    def test_render_with_due_date(self) -> None:
        """Test todo with due date."""
        content = render_todo(
            title="Urgent Task",
            prioritaet=TodoPrioritaet.HOCH,
            faellig=date(2026, 2, 1),
            erstellt=date(2026, 1, 18),
        )

        assert "prioritaet: hoch" in content
        assert "faellig: 2026-02-01" in content

    def test_render_without_due_date(self) -> None:
        """Test todo without due date has empty faellig."""
        content = render_todo(
            title="No Due Date",
            prioritaet=TodoPrioritaet.NIEDRIG,
            erstellt=date(2026, 1, 18),
        )

        assert "faellig:" in content
        assert "prioritaet: niedrig" in content

    def test_render_with_string_priority(self) -> None:
        """Test todo with string priority."""
        content = render_todo(
            title="String Priority",
            prioritaet="hoch",
            erstellt=date(2026, 1, 18),
        )

        assert "prioritaet: hoch" in content


class TestRenderEreignis:
    """Tests for ereignis template rendering."""

    def test_render_basic(self) -> None:
        """Test basic ereignis rendering."""
        content = render_ereignis(
            title="Meeting",
            datum=date(2026, 1, 20),
            erstellt=date(2026, 1, 18),
        )

        assert "datum: 2026-01-20" in content
        assert "erstellt: 2026-01-18" in content
        assert "# Meeting" in content

    def test_render_with_time_and_location(self) -> None:
        """Test ereignis with time and location."""
        content = render_ereignis(
            title="Zahnarzt",
            datum=date(2026, 1, 20),
            uhrzeit=time(14, 30),
            ort="Praxis Dr. Mueller",
            erstellt=date(2026, 1, 18),
        )

        assert 'uhrzeit: "14:30"' in content
        assert "ort: Praxis Dr. Mueller" in content

    def test_render_without_optional_fields(self) -> None:
        """Test ereignis without optional fields."""
        content = render_ereignis(
            title="Simple Event",
            datum=date(2026, 1, 20),
            erstellt=date(2026, 1, 18),
        )

        assert 'uhrzeit: ""' in content
        assert "ort:" in content


class TestRenderGeschehnis:
    """Tests for geschehnis template rendering."""

    def test_render_basic(self) -> None:
        """Test basic geschehnis rendering."""
        content = render_geschehnis(
            title="Projekt abgeschlossen",
            kategorie="Arbeit",
            datum=date(2026, 1, 18),
        )

        assert "datum: 2026-01-18" in content
        assert "kategorie: Arbeit" in content
        assert "# Projekt abgeschlossen" in content

    def test_render_defaults_to_today(self) -> None:
        """Test geschehnis defaults to today's date."""
        content = render_geschehnis(
            title="Test",
            kategorie="Test",
        )

        today = date.today().strftime("%Y-%m-%d")
        assert f"datum: {today}" in content


class TestRenderDailyNote:
    """Tests for daily note template rendering."""

    def test_render_basic(self) -> None:
        """Test basic daily note rendering."""
        # 2026-01-18 is a Sunday
        content = render_daily_note(datum=date(2026, 1, 18))

        assert "datum: 2026-01-18" in content
        assert "wochentag: Sonntag" in content
        assert "# Sonntag, 18.01.2026" in content

    def test_render_has_sections(self) -> None:
        """Test daily note has expected sections."""
        content = render_daily_note(datum=date(2026, 1, 18))

        assert "## Morgendliche Reflexion" in content
        assert "## Tagesereignisse" in content
        assert "## Abendreflexion" in content

    def test_render_has_gewohnheiten(self) -> None:
        """Test daily note has habit tracking."""
        content = render_daily_note(datum=date(2026, 1, 18))

        assert "gewohnheiten:" in content
        assert "sport: false" in content
        assert "lesen: false" in content
        assert "meditation: false" in content
        assert "wasser: false" in content

    def test_render_defaults_to_today(self) -> None:
        """Test daily note defaults to today."""
        content = render_daily_note()

        today = date.today()
        assert f"datum: {today.strftime('%Y-%m-%d')}" in content
