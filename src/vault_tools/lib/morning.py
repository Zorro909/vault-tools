"""Morning message generation logic."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

from vault_tools.lib.config import get_settings
from vault_tools.lib.exceptions import ParseError
from vault_tools.lib.logging import get_logger
from vault_tools.lib.parser import parse_file
from vault_tools.lib.templates import (
    GERMAN_WEEKDAYS,
    format_date_german,
    get_weekday_german,
    render_template,
)
from vault_tools.lib.vault_ops import (
    _list_documents_in_folder,
    list_ereignisse,
    list_todos,
    parse_relative_date,
)
from vault_tools.models.document import Document
from vault_tools.models.frontmatter import (
    Gewohnheiten,
    TodoPrioritaet,
    TodoStatus,
)
from vault_tools.models.morning import (
    HabitStats,
    ImprovementTip,
    MorningContextData,
    MorningEvent,
    MorningMessageData,
    MorningSection,
    MorningTodo,
    SuccessData,
    WeeklySummary,
)

if TYPE_CHECKING:
    from vault_tools.lib.config import Settings

logger = get_logger(__name__)

# Rotation schedule: which sections to show on each weekday (Monday=0)
ROTATION_SCHEDULE: dict[int, list[str]] = {
    0: ["greeting", "events", "improvement", "todo_reminder", "overdue"],  # Mo
    1: ["greeting", "events", "successes", "overdue"],  # Di
    2: ["greeting", "events", "improvement", "overdue"],  # Mi
    3: ["greeting", "events", "successes", "todo_reminder", "overdue"],  # Do
    4: ["greeting", "events", "improvement", "overdue"],  # Fr
    5: ["greeting", "events", "successes", "overdue"],  # Sa
    6: ["greeting", "events", "weekly_summary", "overdue"],  # So
}

# Section titles in German
SECTION_TITLES: dict[str, str] = {
    "greeting": "Guten Morgen",
    "events": "Termine heute",
    "overdue": "Ueberfaellige Aufgaben",
    "todo_reminder": "Vergessene Aufgaben",
    "successes": "Erfolge",
    "improvement": "Verbesserungstipps",
    "weekly_summary": "Wochenrueckblick",
}

# Default tips when no habit data is available
DEFAULT_TIPS: list[ImprovementTip] = [
    ImprovementTip(text="Beginne den Tag mit einem Glas Wasser.", category="wellness"),
    ImprovementTip(text="Plane 3 wichtige Aufgaben fuer heute.", category="productivity"),
    ImprovementTip(text="Nimm dir 5 Minuten zum Durchatmen.", category="wellness"),
    ImprovementTip(
        text="Schreibe eine Sache auf, fuer die du dankbar bist.", category="mindfulness"
    ),
    ImprovementTip(
        text="Mache einen kurzen Spaziergang an der frischen Luft.", category="wellness"
    ),
]


def generate_greeting(target_date: date) -> str:
    """Generate a personalized greeting for the given date.

    Args:
        target_date: The date to generate greeting for

    Returns:
        Greeting string with weekday and date
    """
    weekday = get_weekday_german(target_date)
    formatted_date = format_date_german(target_date)
    return f"Guten Morgen! Heute ist {weekday}, der {formatted_date}."


def get_todays_events(
    target_date: date,
    settings: Settings | None = None,
) -> list[MorningEvent]:
    """Get events scheduled for the given date, sorted by time.

    Args:
        target_date: Date to get events for
        settings: Optional settings

    Returns:
        List of events sorted by time
    """
    if settings is None:
        settings = get_settings()

    # Get all events for the target date
    documents, _ = list_ereignisse(
        date_from=target_date,
        date_to=target_date,
        limit=100,
        settings=settings,
    )

    events: list[MorningEvent] = []
    for doc in documents:
        fm = doc.frontmatter_raw
        datum = fm.get("datum")

        # Parse date if needed
        if isinstance(datum, str):
            try:
                datum = parse_relative_date(datum)
            except ValueError:
                continue

        if not isinstance(datum, date) or datum != target_date:
            continue

        uhrzeit = fm.get("uhrzeit")
        if uhrzeit is not None:
            uhrzeit = str(uhrzeit)

        ort = fm.get("ort")
        ort_str = str(ort) if ort is not None else None

        events.append(
            MorningEvent(
                title=doc.title,
                datum=datum,
                uhrzeit=uhrzeit,
                ort=ort_str,
                path=doc.path,
            )
        )

    # Sort by time (None last)
    def time_sort_key(e: MorningEvent) -> tuple[int, str]:
        if e.uhrzeit is None:
            return (1, "")
        return (0, e.uhrzeit)

    return sorted(events, key=time_sort_key)


def get_overdue_todos(
    target_date: date,
    settings: Settings | None = None,
) -> list[MorningTodo]:
    """Get todos that are overdue as of the target date.

    Args:
        target_date: Reference date for overdue calculation
        settings: Optional settings

    Returns:
        List of overdue todos sorted by priority
    """
    if settings is None:
        settings = get_settings()

    # Get all open todos
    documents, _ = list_todos(
        status=TodoStatus.OFFEN,
        limit=100,
        settings=settings,
    )

    overdue: list[MorningTodo] = []
    for doc in documents:
        fm = doc.frontmatter_raw
        faellig = fm.get("faellig")

        if faellig is None:
            continue

        # Parse date if needed
        if isinstance(faellig, str):
            try:
                faellig = parse_relative_date(faellig)
            except ValueError:
                continue

        if not isinstance(faellig, date):
            continue

        if faellig >= target_date:
            continue  # Not overdue

        days_overdue = (target_date - faellig).days

        # Parse priority
        prio_raw = fm.get("prioritaet", "mittel")
        try:
            prioritaet = (
                TodoPrioritaet(prio_raw) if isinstance(prio_raw, str) else TodoPrioritaet.MITTEL
            )
        except ValueError:
            prioritaet = TodoPrioritaet.MITTEL

        # Parse erstellt
        erstellt = fm.get("erstellt")
        if isinstance(erstellt, str):
            try:
                erstellt = parse_relative_date(erstellt)
            except ValueError:
                erstellt = None

        days_old = 0
        if isinstance(erstellt, date):
            days_old = (target_date - erstellt).days

        overdue.append(
            MorningTodo(
                title=doc.title,
                prioritaet=prioritaet,
                faellig=faellig,
                erstellt=erstellt if isinstance(erstellt, date) else None,
                days_overdue=days_overdue,
                days_old=days_old,
                path=doc.path,
            )
        )

    # Sort by priority (hoch first) then by days overdue
    priority_order = {TodoPrioritaet.HOCH: 0, TodoPrioritaet.MITTEL: 1, TodoPrioritaet.NIEDRIG: 2}
    return sorted(overdue, key=lambda t: (priority_order.get(t.prioritaet, 1), -t.days_overdue))


def get_forgotten_todos(
    days_threshold: int = 7,
    max_todos: int = 3,
    settings: Settings | None = None,
) -> list[MorningTodo]:
    """Get old open todos without a due date that might be forgotten.

    Args:
        days_threshold: Minimum age in days to be considered forgotten
        max_todos: Maximum number of todos to return
        settings: Optional settings

    Returns:
        List of forgotten todos
    """
    if settings is None:
        settings = get_settings()

    today = date.today()

    # Get all open todos
    documents, _ = list_todos(
        status=TodoStatus.OFFEN,
        limit=100,
        settings=settings,
    )

    forgotten: list[MorningTodo] = []
    for doc in documents:
        fm = doc.frontmatter_raw

        # Only consider todos without due date
        if fm.get("faellig") is not None:
            continue

        erstellt = fm.get("erstellt")
        if erstellt is None:
            continue

        # Parse date if needed
        if isinstance(erstellt, str):
            try:
                erstellt = parse_relative_date(erstellt)
            except ValueError:
                continue

        if not isinstance(erstellt, date):
            continue

        days_old = (today - erstellt).days
        if days_old < days_threshold:
            continue

        # Parse priority
        prio_raw = fm.get("prioritaet", "mittel")
        try:
            prioritaet = (
                TodoPrioritaet(prio_raw) if isinstance(prio_raw, str) else TodoPrioritaet.MITTEL
            )
        except ValueError:
            prioritaet = TodoPrioritaet.MITTEL

        forgotten.append(
            MorningTodo(
                title=doc.title,
                prioritaet=prioritaet,
                faellig=None,
                erstellt=erstellt,
                days_overdue=0,
                days_old=days_old,
                path=doc.path,
            )
        )

    # Sort by age (oldest first) and limit
    return sorted(forgotten, key=lambda t: -t.days_old)[:max_todos]


def _list_daily_notes(
    date_from: date,
    date_to: date,
    settings: Settings | None = None,
) -> list[Document]:
    """List daily notes in a date range.

    Args:
        date_from: Start date (inclusive)
        date_to: End date (inclusive)
        settings: Optional settings

    Returns:
        List of daily note documents
    """
    if settings is None:
        settings = get_settings()

    folder = settings.vault.path / settings.vault.folders.daily
    archive_folder = settings.vault.folders.archive

    files = _list_documents_in_folder(folder, include_archived=False, archive_folder=archive_folder)

    documents: list[Document] = []
    for file_path in files:
        try:
            doc = parse_file(file_path, vault_path=settings.vault.path)
        except (ParseError, FileNotFoundError):
            continue

        # Filter by date
        fm = doc.frontmatter_raw
        datum = fm.get("datum")

        if datum is None:
            # Try to extract date from filename (YYYY-MM-DD.md)
            try:
                datum = date.fromisoformat(doc.path.stem)
            except ValueError:
                continue

        if isinstance(datum, str):
            try:
                datum = parse_relative_date(datum)
            except ValueError:
                continue

        if not isinstance(datum, date):
            continue

        if date_from <= datum <= date_to:
            documents.append(doc)

    return documents


def _get_habit_stats(
    days_lookback: int = 7,
    settings: Settings | None = None,
) -> list[HabitStats]:
    """Calculate habit statistics from daily notes.

    Args:
        days_lookback: Number of days to look back
        settings: Optional settings

    Returns:
        List of habit statistics
    """
    if settings is None:
        settings = get_settings()

    today = date.today()
    start_date = today - timedelta(days=days_lookback)

    daily_notes = _list_daily_notes(start_date, today, settings)

    # Sort by date
    def get_note_date(doc: Document) -> date:
        fm = doc.frontmatter_raw
        datum = fm.get("datum")
        if isinstance(datum, date):
            return datum
        if isinstance(datum, str):
            try:
                return parse_relative_date(datum)
            except ValueError:
                pass
        try:
            return date.fromisoformat(doc.path.stem)
        except ValueError:
            return date.min

    daily_notes.sort(key=get_note_date)

    # Track each habit
    habits = ["sport", "lesen", "meditation", "wasser"]
    stats: dict[str, dict[str, int]] = {
        h: {"tracked": 0, "completed": 0, "streak": 0, "last_completed": 0} for h in habits
    }

    # Process notes in order
    prev_date: date | None = None
    for doc in daily_notes:
        fm = doc.frontmatter_raw
        gewohnheiten_raw = fm.get("gewohnheiten")

        if gewohnheiten_raw is None:
            continue

        # Parse gewohnheiten
        if isinstance(gewohnheiten_raw, dict):
            gewohnheiten = Gewohnheiten(**gewohnheiten_raw)
        elif isinstance(gewohnheiten_raw, Gewohnheiten):
            gewohnheiten = gewohnheiten_raw
        else:
            continue

        note_date = get_note_date(doc)

        for habit in habits:
            value = getattr(gewohnheiten, habit, False)
            if value is None:
                continue

            stats[habit]["tracked"] += 1

            if value:
                stats[habit]["completed"] += 1

                # Update streak
                if prev_date is None or (note_date - prev_date).days == 1:
                    stats[habit]["streak"] += 1
                else:
                    stats[habit]["streak"] = 1
            else:
                stats[habit]["streak"] = 0

        prev_date = note_date

    # Convert to HabitStats
    result: list[HabitStats] = []
    for habit in habits:
        s = stats[habit]
        if s["tracked"] > 0:
            result.append(
                HabitStats(
                    name=habit.capitalize(),
                    days_tracked=s["tracked"],
                    days_completed=s["completed"],
                    current_streak=s["streak"],
                )
            )

    return result


def get_recent_successes(
    days_lookback: int = 7,
    settings: Settings | None = None,
) -> SuccessData:
    """Get recent successes (completed todos, habit streaks).

    Args:
        days_lookback: Number of days to look back
        settings: Optional settings

    Returns:
        Success data with completed todos and habit streaks
    """
    if settings is None:
        settings = get_settings()

    today = date.today()
    start_date = today - timedelta(days=days_lookback)

    # Get completed todos in the period
    documents, _ = list_todos(
        status=TodoStatus.ERLEDIGT,
        limit=100,
        settings=settings,
    )

    completed_todos: list[MorningTodo] = []
    for doc in documents:
        fm = doc.frontmatter_raw
        erledigt = fm.get("erledigt")

        if erledigt is None:
            continue

        if isinstance(erledigt, str):
            try:
                erledigt = parse_relative_date(erledigt)
            except ValueError:
                continue

        if not isinstance(erledigt, date):
            continue

        if erledigt < start_date:
            continue

        # Parse priority
        prio_raw = fm.get("prioritaet", "mittel")
        try:
            prioritaet = (
                TodoPrioritaet(prio_raw) if isinstance(prio_raw, str) else TodoPrioritaet.MITTEL
            )
        except ValueError:
            prioritaet = TodoPrioritaet.MITTEL

        completed_todos.append(
            MorningTodo(
                title=doc.title,
                prioritaet=prioritaet,
                faellig=None,
                erstellt=None,
                days_overdue=0,
                days_old=0,
                path=doc.path,
            )
        )

    # Get habit streaks
    habit_stats = _get_habit_stats(days_lookback, settings)
    active_streaks = [h for h in habit_stats if h.current_streak >= 2]

    # Generate message
    messages: list[str] = []
    if completed_todos:
        messages.append(f"{len(completed_todos)} Aufgaben erledigt")
    if active_streaks:
        streak_names = [f"{h.name} ({h.current_streak} Tage)" for h in active_streaks]
        messages.append(f"Aktive Streaks: {', '.join(streak_names)}")

    return SuccessData(
        completed_todos=completed_todos[:5],  # Limit to 5
        habit_streaks=active_streaks,
        message=" | ".join(messages) if messages else "Weiter so!",
    )


def get_improvement_tips(
    days_lookback: int = 7,
    settings: Settings | None = None,
) -> list[ImprovementTip]:
    """Get improvement tips based on habit data or defaults.

    Args:
        days_lookback: Number of days to look back for habit data
        settings: Optional settings

    Returns:
        List of improvement tips
    """
    if settings is None:
        settings = get_settings()

    habit_stats = _get_habit_stats(days_lookback, settings)

    # If no habit data, return default tips
    if not habit_stats:
        # Return 2 random-ish tips based on day
        today = date.today()
        idx = today.toordinal() % len(DEFAULT_TIPS)
        return [DEFAULT_TIPS[idx], DEFAULT_TIPS[(idx + 2) % len(DEFAULT_TIPS)]]

    # Generate tips based on low-performing habits
    tips: list[ImprovementTip] = []

    for habit in habit_stats:
        if habit.days_tracked == 0:
            continue

        rate = habit.completion_rate
        if rate < 50:
            if habit.name.lower() == "sport":
                tips.append(
                    ImprovementTip(
                        text=f"Deine Sport-Rate ist bei {rate:.0f}%. Versuche heute 10 Minuten Bewegung.",
                        category="wellness",
                    )
                )
            elif habit.name.lower() == "lesen":
                tips.append(
                    ImprovementTip(
                        text=f"Lesen kommt zu kurz ({rate:.0f}%). Schon 10 Minuten vor dem Schlafen helfen.",
                        category="productivity",
                    )
                )
            elif habit.name.lower() == "meditation":
                tips.append(
                    ImprovementTip(
                        text=f"Meditation nur {rate:.0f}%. Starte mit 3 Minuten morgens.",
                        category="mindfulness",
                    )
                )
            elif habit.name.lower() == "wasser":
                tips.append(
                    ImprovementTip(
                        text=f"Wasser-Tracking bei {rate:.0f}%. Stelle eine Flasche auf den Schreibtisch.",
                        category="wellness",
                    )
                )

    # If no habit-based tips, use defaults
    if not tips:
        today = date.today()
        idx = today.toordinal() % len(DEFAULT_TIPS)
        tips = [DEFAULT_TIPS[idx]]

    return tips[:3]  # Max 3 tips


def get_weekly_summary(
    target_date: date,
    settings: Settings | None = None,
) -> WeeklySummary:
    """Get summary of the past week.

    Args:
        target_date: Reference date (end of week)
        settings: Optional settings

    Returns:
        Weekly summary data
    """
    if settings is None:
        settings = get_settings()

    # Week is Mon-Sun
    days_since_monday = target_date.weekday()
    week_start = target_date - timedelta(days=days_since_monday)
    week_end = target_date

    # Count completed todos this week
    documents, _ = list_todos(
        status=TodoStatus.ERLEDIGT,
        limit=100,
        settings=settings,
    )

    todos_completed = 0
    for doc in documents:
        fm = doc.frontmatter_raw
        erledigt = fm.get("erledigt")

        if erledigt is None:
            continue

        if isinstance(erledigt, str):
            try:
                erledigt = parse_relative_date(erledigt)
            except ValueError:
                continue

        if isinstance(erledigt, date) and week_start <= erledigt <= week_end:
            todos_completed += 1

    # Count events this week
    events, _ = list_ereignisse(
        date_from=week_start,
        date_to=week_end,
        limit=100,
        settings=settings,
    )
    events_count = len(events)

    # Get daily notes for averages
    daily_notes = _list_daily_notes(week_start, week_end, settings)

    stimmung_values: list[int] = []
    energie_values: list[int] = []

    for doc in daily_notes:
        fm = doc.frontmatter_raw
        stimmung = fm.get("stimmung")
        energie = fm.get("energie")

        if isinstance(stimmung, int) and 1 <= stimmung <= 5:
            stimmung_values.append(stimmung)
        if isinstance(energie, int) and 1 <= energie <= 5:
            energie_values.append(energie)

    avg_stimmung = sum(stimmung_values) / len(stimmung_values) if stimmung_values else None
    avg_energie = sum(energie_values) / len(energie_values) if energie_values else None

    return WeeklySummary(
        week_start=week_start,
        week_end=week_end,
        todos_completed=todos_completed,
        events_count=events_count,
        avg_stimmung=avg_stimmung,
        avg_energie=avg_energie,
    )


def get_rotation_sections(weekday: int) -> list[str]:
    """Get sections to display for a given weekday.

    Args:
        weekday: Day of week (0=Monday, 6=Sunday)

    Returns:
        List of section names to display
    """
    return ROTATION_SCHEDULE.get(weekday, ROTATION_SCHEDULE[0])


def _build_section(
    name: str,
    content_lines: list[str],
) -> MorningSection:
    """Build a section with proper title and content.

    Args:
        name: Section name
        content_lines: Lines of content

    Returns:
        MorningSection object
    """
    title = SECTION_TITLES.get(name, name.replace("_", " ").title())
    content = "\n".join(content_lines)
    has_data = bool(content_lines)

    return MorningSection(
        name=name,
        title=title,
        content=content,
        has_data=has_data,
    )


def generate_message(
    target_date: date | str | None = None,
    sections: list[str] | None = None,
    settings: Settings | None = None,
) -> MorningMessageData:
    """Generate the complete morning message.

    Args:
        target_date: Date to generate message for (default: today)
        sections: Custom list of sections (default: rotation schedule)
        settings: Optional settings

    Returns:
        Complete morning message data
    """
    if settings is None:
        settings = get_settings()

    # Parse target date
    if target_date is None:
        target_date = date.today()
    elif isinstance(target_date, str):
        target_date = parse_relative_date(target_date)

    weekday = target_date.weekday()
    weekday_name = GERMAN_WEEKDAYS[weekday]

    # Determine sections
    if sections is None:
        sections = get_rotation_sections(weekday)

    # Generate greeting
    greeting = generate_greeting(target_date)

    # Gather data for each section
    events: list[MorningEvent] = []
    overdue_todos: list[MorningTodo] = []
    forgotten_todos: list[MorningTodo] = []
    successes: SuccessData | None = None
    weekly_summary: WeeklySummary | None = None
    improvement_tips: list[ImprovementTip] = []
    built_sections: list[MorningSection] = []

    days_lookback = settings.morning.days_lookback
    max_forgotten = settings.morning.max_forgotten_todos

    for section_name in sections:
        if section_name == "greeting":
            built_sections.append(
                MorningSection(
                    name="greeting",
                    title="",
                    content=greeting,
                    has_data=True,
                )
            )

        elif section_name == "events":
            events = get_todays_events(target_date, settings)
            lines: list[str] = []
            for event in events:
                time_str = f"{event.uhrzeit} - " if event.uhrzeit else ""
                ort_str = f" ({event.ort})" if event.ort else ""
                lines.append(f"- {time_str}{event.title}{ort_str}")

            if lines:
                built_sections.append(_build_section("events", lines))
            else:
                built_sections.append(
                    MorningSection(
                        name="events",
                        title=SECTION_TITLES["events"],
                        content="Keine Termine heute.",
                        has_data=False,
                    )
                )

        elif section_name == "overdue":
            overdue_todos = get_overdue_todos(target_date, settings)
            lines = []
            for todo in overdue_todos:
                prio = (
                    f"[{todo.prioritaet.value}]" if todo.prioritaet != TodoPrioritaet.MITTEL else ""
                )
                days = f"({todo.days_overdue} Tage ueberfaellig)"
                lines.append(f"- {prio} {todo.title} {days}".strip())

            if lines:
                built_sections.append(_build_section("overdue", lines))
            # Skip section if no overdue todos

        elif section_name == "todo_reminder":
            forgotten_todos = get_forgotten_todos(days_lookback, max_forgotten, settings)
            lines = []
            for todo in forgotten_todos:
                days = f"(erstellt vor {todo.days_old} Tagen)"
                lines.append(f"- {todo.title} {days}")

            if lines:
                built_sections.append(_build_section("todo_reminder", lines))
            # Skip section if no forgotten todos

        elif section_name == "successes":
            successes = get_recent_successes(days_lookback, settings)
            lines = []
            if successes.completed_todos:
                lines.append(f"**Erledigt:** {len(successes.completed_todos)} Aufgaben")
                for todo in successes.completed_todos[:3]:
                    lines.append(f"  - {todo.title}")
            if successes.habit_streaks:
                streak_info = [
                    f"{h.name}: {h.current_streak} Tage" for h in successes.habit_streaks
                ]
                lines.append(f"**Aktive Streaks:** {', '.join(streak_info)}")

            if lines:
                built_sections.append(_build_section("successes", lines))
            else:
                built_sections.append(
                    MorningSection(
                        name="successes",
                        title=SECTION_TITLES["successes"],
                        content="Weiter so! Jeder Tag ist ein neuer Anfang.",
                        has_data=False,
                    )
                )

        elif section_name == "improvement":
            improvement_tips = get_improvement_tips(days_lookback, settings)
            lines = [f"- {tip.text}" for tip in improvement_tips]

            if lines:
                built_sections.append(_build_section("improvement", lines))

        elif section_name == "weekly_summary":
            weekly_summary = get_weekly_summary(target_date, settings)
            lines = [
                f"**Woche:** {format_date_german(weekly_summary.week_start)} - {format_date_german(weekly_summary.week_end)}",
                f"**Aufgaben erledigt:** {weekly_summary.todos_completed}",
                f"**Termine:** {weekly_summary.events_count}",
            ]
            if weekly_summary.avg_stimmung is not None:
                lines.append(f"**Durchschnittliche Stimmung:** {weekly_summary.avg_stimmung:.1f}/5")
            if weekly_summary.avg_energie is not None:
                lines.append(f"**Durchschnittliche Energie:** {weekly_summary.avg_energie:.1f}/5")

            built_sections.append(_build_section("weekly_summary", lines))

    return MorningMessageData(
        date=target_date,
        weekday=weekday_name,
        greeting=greeting,
        sections=built_sections,
        events=events,
        overdue_todos=overdue_todos,
        forgotten_todos=forgotten_todos,
        successes=successes,
        weekly_summary=weekly_summary,
        improvement_tips=improvement_tips,
    )


def render_morning_message(data: MorningMessageData) -> str:
    """Render morning message data to markdown.

    Args:
        data: Morning message data

    Returns:
        Rendered markdown string
    """
    return render_template(
        "morning.md.j2",
        data=data,
        format_date_german=format_date_german,
    )


def gather_context(
    target_date: date | str | None = None,
    settings: Settings | None = None,
) -> MorningContextData:
    """Gather raw context data for AI assistant consumption.

    Returns only raw data with source paths, no formatting or pre-rendered content.
    Designed for an AI assistant to consume and generate its own personalized message.

    Args:
        target_date: Date to gather context for (default: today)
        settings: Optional settings

    Returns:
        Raw context data for AI consumption
    """
    if settings is None:
        settings = get_settings()

    # Parse target date
    if target_date is None:
        target_date = date.today()
    elif isinstance(target_date, str):
        target_date = parse_relative_date(target_date)

    weekday = target_date.weekday()
    days_lookback = settings.morning.days_lookback
    max_forgotten = settings.morning.max_forgotten_todos

    # Gather raw data
    events = get_todays_events(target_date, settings)
    overdue_todos = get_overdue_todos(target_date, settings)
    forgotten_todos = get_forgotten_todos(days_lookback, max_forgotten, settings)

    # Get completed todos and habit stats
    successes = get_recent_successes(days_lookback, settings)
    completed_todos = successes.completed_todos if successes else []
    habit_stats = successes.habit_streaks if successes else []

    # Weekly summary (always include for context)
    weekly_summary = get_weekly_summary(target_date, settings)

    return MorningContextData(
        date=target_date,
        weekday=weekday,
        events=events,
        overdue_todos=overdue_todos,
        forgotten_todos=forgotten_todos,
        completed_todos=completed_todos,
        habit_stats=habit_stats,
        weekly_summary=weekly_summary,
    )
