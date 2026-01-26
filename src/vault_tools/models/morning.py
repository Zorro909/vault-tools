"""Pydantic models for morning message generation."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vault_tools.models.frontmatter import TodoPrioritaet


class MorningEvent(BaseModel):
    """An event scheduled for a specific day."""

    title: str
    datum: date
    uhrzeit: str | None = None
    ort: str | None = None
    path: Path

    model_config = ConfigDict(frozen=True)


class MorningTodo(BaseModel):
    """A todo item with calculated timing info."""

    title: str
    prioritaet: TodoPrioritaet
    faellig: date | None = None
    erstellt: date | None = None
    days_overdue: int = 0
    days_old: int = 0
    path: Path

    model_config = ConfigDict(frozen=True)


class HabitStats(BaseModel):
    """Statistics for a single habit."""

    name: str
    days_tracked: int = 0
    days_completed: int = 0
    current_streak: int = 0

    model_config = ConfigDict(frozen=True)

    @property
    def completion_rate(self) -> float:
        """Calculate completion rate as percentage."""
        if self.days_tracked == 0:
            return 0.0
        return (self.days_completed / self.days_tracked) * 100


class WeeklySummary(BaseModel):
    """Summary of the past week's activity."""

    week_start: date
    week_end: date
    todos_completed: int = 0
    events_count: int = 0
    avg_stimmung: float | None = None
    avg_energie: float | None = None

    model_config = ConfigDict(frozen=True)


class SuccessData(BaseModel):
    """Recent successes and achievements."""

    completed_todos: list[MorningTodo] = Field(default_factory=list)
    habit_streaks: list[HabitStats] = Field(default_factory=list)
    message: str = ""

    model_config = ConfigDict(frozen=True)


class ImprovementTip(BaseModel):
    """A tip for improvement based on habits/patterns."""

    text: str
    category: str  # wellness, productivity, etc.

    model_config = ConfigDict(frozen=True)


class MorningSection(BaseModel):
    """A section in the morning message."""

    name: str
    title: str
    content: str
    has_data: bool = True

    model_config = ConfigDict(frozen=True)


class MorningMessageData(BaseModel):
    """Complete data container for the morning message (rich mode)."""

    date: date
    weekday: str
    greeting: str
    sections: list[MorningSection] = Field(default_factory=list)
    events: list[MorningEvent] = Field(default_factory=list)
    overdue_todos: list[MorningTodo] = Field(default_factory=list)
    forgotten_todos: list[MorningTodo] = Field(default_factory=list)
    successes: SuccessData | None = None
    weekly_summary: WeeklySummary | None = None
    improvement_tips: list[ImprovementTip] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True)


class MorningContextData(BaseModel):
    """Raw context data for AI assistants (JSON mode).

    Contains only raw data with source paths, no formatting or titles.
    Designed for an AI assistant to consume and generate its own message.
    """

    date: date
    weekday: int  # 0=Monday, 6=Sunday
    events: list[MorningEvent] = Field(default_factory=list)
    overdue_todos: list[MorningTodo] = Field(default_factory=list)
    forgotten_todos: list[MorningTodo] = Field(default_factory=list)
    completed_todos: list[MorningTodo] = Field(default_factory=list)
    habit_stats: list[HabitStats] = Field(default_factory=list)
    weekly_summary: WeeklySummary | None = None

    model_config = ConfigDict(frozen=True)
