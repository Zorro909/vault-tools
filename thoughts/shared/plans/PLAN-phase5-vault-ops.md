# Plan: Phase 5 - Vault-Operationen (CRUD)

## Ziel

Implementierung von CRUD-Operationen für Todos, Ereignisse, Geschehnisse, Daily Notes mit Frontmatter-Management und Archivierung.

---

## Design-Entscheidungen (geklaert)

| Bereich | Entscheidung |
|---------|--------------|
| **Dateinamen** | todos: `title.md`, ereignisse: `YYYY-MM-DD-title.md`, geschehnisse: `YYYY-MM-DD-title.md`, daily: `YYYY-MM-DD.md` |
| **Duplikate (create)** | Numerischer Suffix: `title-2.md`, `title-3.md` |
| **Duplikate (archive)** | Timestamp-Suffix: `title-20260118-143022.md` |
| **Pfade in CLI** | Relativ zum Vault-Root (nicht cwd) |
| **List-Output** | Rich Table (Title, Status/Date, Priority/Category, Path) + `--json` fuer einzelnes JSON-Objekt |
| **Sortierung** | Nach Datum, dann Prioritaet |
| **Validierung** | Warnung bei fragwuerdigen Werten (z.B. Faelligkeitsdatum in Vergangenheit), aber fortfahren |
| **Zeitformat** | Nur `HH:MM` (24h), strikt |
| **Kategorie** | Freier Text |
| **Wochentage** | Deutsch hardcoded (Montag, Dienstag, ...) |
| **Show-Befehl** | Raw Content (cat) |
| **Index-Sync** | Auto-Update wenn DB verfuegbar, Warnung wenn offline |
| **Frontmatter-Update** | Nur schema-validierte Felder erlaubt |
| **Daily-Befehl** | Nur Pfad ausgeben, kein Editor oeffnen |
| **Relative Daten** | Voll unterstuetzt: today, tomorrow, yesterday, +Nd, -Nd, +Nw, -Nw, +Nm, -Nm |
| **Archivierte Dateien** | Standardmaessig ausgeschlossen, `--include-archived` Flag |
| **Fehlermeldungen** | Deutsch |
| **Slugify** | Buchstaben + Zahlen + Underscore, Umlaute → ae/oe/ue/ss |
| **Dry-Run** | Nicht implementiert |
| **List-Limit** | Default 10, `--limit N`, `--all`, `--page N` fuer Pagination |

---

## Abhaengigkeiten (aus Phase 0-4)

| Modul | Funktion | Status |
|-------|----------|--------|
| `models/frontmatter.py` | TodoFrontmatter, EreignisFrontmatter, etc. | ✓ vorhanden |
| `models/document.py` | Document, Section | ✓ vorhanden |
| `lib/parser.py` | parse_file, repair_frontmatter | ✓ vorhanden |
| `lib/config.py` | Settings, VaultConfig, VaultFolders | ✓ vorhanden |
| `lib/exceptions.py` | VaultToolsError-Hierarchie | ✓ vorhanden |

## Implementation Tasks

### Task 1: lib/vault_ops.py - Core CRUD Logic

**Dateipfad:** `src/vault_tools/lib/vault_ops.py`

```python
# Hilfs-Funktionen:

def slugify(text: str) -> str
    """Konvertiert Text zu Dateinamen.
    - ä→ae, ö→oe, ü→ue, ß→ss
    - Spaces → Bindestriche
    - Nur a-z, 0-9, _ behalten
    - Lowercase
    """

def parse_relative_date(value: str) -> date
    """Parst relative Datumsangaben.
    Unterstuetzt: today, tomorrow, yesterday, +Nd, -Nd, +Nw, -Nw, +Nm, -Nm, YYYY-MM-DD
    """

def get_unique_path(base_path: Path) -> Path
    """Findet eindeutigen Pfad mit numerischem Suffix wenn noetig.
    title.md → title-2.md → title-3.md
    """

def get_archive_path(original_path: Path) -> Path
    """Generiert Archiv-Pfad mit Timestamp-Suffix wenn noetig.
    todos/x.md → _archiv/todos/x-20260118-143022.md (wenn x.md existiert)
    """

GERMAN_WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

# CRUD-Funktionen:

def create_todo(title: str, priority: TodoPrioritaet = MITTEL, due: date | None = None) -> Path
    """Erstellt neues Todo.
    - Dateiname: {slugify(title)}.md (mit Suffix wenn existiert)
    - Warnt wenn due in Vergangenheit
    - Gibt Pfad zurueck
    """

def create_ereignis(title: str, datum: date, uhrzeit: time | None, ort: str | None) -> Path
    """Erstellt neues Ereignis.
    - Dateiname: {datum}-{slugify(title)}.md
    - uhrzeit muss HH:MM Format sein
    """

def create_geschehnis(title: str, kategorie: str) -> Path
    """Erstellt neues Geschehnis.
    - Dateiname: {heute}-{slugify(title)}.md
    - kategorie ist Freitext
    """

def get_or_create_daily_note(datum: date | None = None) -> Path
    """Holt oder erstellt Daily Note.
    - Dateiname: {datum}.md
    - Wochentag in Deutsch (Montag, ...)
    """

def complete_todo(path: Path, sync_index: bool = True) -> None
    """Setzt status=erledigt, fuegt erledigt-Datum hinzu.
    - sync_index=True: versucht Index-Update, warnt wenn DB offline
    """

def reopen_todo(path: Path, sync_index: bool = True) -> None
    """Setzt status=offen, entfernt erledigt-Datum."""

def update_frontmatter(path: Path, updates: dict[str, Any]) -> None
    """Aktualisiert Frontmatter.
    - Validiert gegen Schema des Dokumenttyps
    - Wirft ValidationError bei unbekannten Feldern
    """

def get_frontmatter(path: Path) -> dict[str, Any]
    """Liest Frontmatter aus Datei."""

def archive_file(path: Path) -> Path
    """Verschiebt nach _archiv/ mit Timestamp-Suffix wenn noetig."""

# List-Funktionen (alle sortieren: Datum, dann Prioritaet):

def list_todos(
    status: TodoStatus | None = None,
    priority: TodoPrioritaet | None = None,
    include_archived: bool = False,
    limit: int = 10,
    offset: int = 0
) -> tuple[list[Document], int]
    """Listet Todos. Returns (documents, total_count) fuer Pagination."""

def list_ereignisse(
    date_from: date | None = None,
    date_to: date | None = None,
    include_archived: bool = False,
    limit: int = 10,
    offset: int = 0
) -> tuple[list[Document], int]
    """Listet Ereignisse im Datumsbereich."""

def list_geschehnisse(
    kategorie: str | None = None,
    include_archived: bool = False,
    limit: int = 10,
    offset: int = 0
) -> tuple[list[Document], int]
    """Listet Geschehnisse."""
```

**Implementation Notes:**
- Alle Operationen arbeiten direkt auf Dateisystem (offline-faehig)
- Verwendet `frontmatter` Library fuer YAML-Manipulation
- Pfade sind immer relativ zum Vault-Root
- Fehlermeldungen auf Deutsch
- Index-Sync optional mit Warnung wenn DB offline

### Task 2: lib/templates.py - Jinja2 Template Engine

**Dateipfad:** `src/vault_tools/lib/templates.py`

```python
from jinja2 import Environment, PackageLoader, select_autoescape

def get_template_env() -> Environment
    """Erstellt Jinja2 Environment mit Template-Pfad."""

def render_template(template_name: str, **context) -> str
    """Rendert Template mit Kontext."""

def render_todo(title: str, priority: TodoPrioritaet, due: date | None = None) -> str
def render_ereignis(title: str, datum: date, uhrzeit: time | None, ort: str | None) -> str
def render_geschehnis(title: str, datum: date, kategorie: str) -> str
def render_daily_note(datum: date) -> str
```

### Task 3: Jinja2 Templates

**Verzeichnis:** `templates/` (Projekt-Root)

**todo.md.j2:**
```markdown
---
status: offen
prioritaet: {{ prioritaet }}
faellig: {{ faellig if faellig else '' }}
erstellt: {{ erstellt }}
---

# {{ title }}

<!-- Inhalt hier -->
```

**ereignis.md.j2:**
```markdown
---
datum: {{ datum }}
uhrzeit: "{{ uhrzeit }}"
ort: {{ ort if ort else '' }}
erstellt: {{ erstellt }}
---

# {{ title }}

<!-- Details hier -->
```

**geschehnis.md.j2:**
```markdown
---
datum: {{ datum }}
kategorie: {{ kategorie }}
---

# {{ title }}

<!-- Beschreibung hier -->
```

**daily_note.md.j2:**
```markdown
---
datum: {{ datum }}
wochentag: {{ wochentag }}
stimmung:
energie:
gewohnheiten:
  sport: false
  lesen: false
  meditation: false
  wasser: false
---

# {{ wochentag }}, {{ datum_formatiert }}

## Morgendliche Reflexion

## Tagesereignisse

## Abendreflexion
```

### Task 4: cli/vault.py - CLI Commands

**Dateipfad:** `src/vault_tools/cli/vault.py`

```python
import click
from rich.console import Console
from rich.table import Table
from vault_tools.lib import vault_ops

# Gemeinsame Optionen fuer alle list-Befehle:
# --limit N (default 10)
# --all (kein Limit)
# --page N (Pagination)
# --json (JSON-Output statt Rich Table)
# --include-archived

# === Todo Commands ===
@click.group()
def todo(): pass

@todo.command('create')
@click.argument('title')
@click.option('--priority', '-p', type=click.Choice(['hoch', 'mittel', 'niedrig']), default='mittel')
@click.option('--due', '-d', help='Faelligkeitsdatum (YYYY-MM-DD, today, +7d, etc.)')
def todo_create(title, priority, due):
    """Erstellt neues Todo."""
    # Warnt auf Deutsch wenn due in Vergangenheit

@todo.command('list')
@click.option('--status', '-s', type=click.Choice(['offen', 'erledigt']))
@click.option('--priority', '-p', type=click.Choice(['hoch', 'mittel', 'niedrig']))
@click.option('--limit', '-l', default=10, help='Max Ergebnisse (default: 10)')
@click.option('--all', 'show_all', is_flag=True, help='Alle Ergebnisse anzeigen')
@click.option('--page', default=1, help='Seite fuer Pagination')
@click.option('--include-archived', is_flag=True)
@click.option('--json', 'as_json', is_flag=True, help='JSON-Ausgabe')
def todo_list(status, priority, limit, show_all, page, include_archived, as_json):
    """Listet Todos. Rich Table: Title | Status | Prioritaet | Faellig | Pfad"""

@todo.command('complete')
@click.argument('path')  # Relativ zu Vault-Root
def todo_complete(path):
    """Markiert Todo als erledigt."""

@todo.command('reopen')
@click.argument('path')
def todo_reopen(path):
    """Oeffnet erledigtes Todo wieder."""

@todo.command('show')
@click.argument('path')
def todo_show(path):
    """Zeigt Dateiinhalt (raw)."""

# === Ereignis Commands ===
@click.group()
def ereignis(): pass

@ereignis.command('create')
@click.argument('title')
@click.option('--date', '-d', required=True, help='Datum (YYYY-MM-DD, today, +7d, etc.)')
@click.option('--time', '-t', help='Uhrzeit (HH:MM)')
@click.option('--location', '-l', help='Ort')
def ereignis_create(title, date, time, location):
    """Erstellt neues Ereignis."""

@ereignis.command('list')
@click.option('--from', 'date_from', help='Von Datum (YYYY-MM-DD, today, -7d, etc.)')
@click.option('--to', 'date_to', help='Bis Datum')
@click.option('--limit', '-l', default=10)
@click.option('--all', 'show_all', is_flag=True)
@click.option('--page', default=1)
@click.option('--include-archived', is_flag=True)
@click.option('--json', 'as_json', is_flag=True)
def ereignis_list(date_from, date_to, limit, show_all, page, include_archived, as_json):
    """Listet Ereignisse. Rich Table: Title | Datum | Uhrzeit | Ort | Pfad"""

@ereignis.command('show')
@click.argument('path')
def ereignis_show(path):
    """Zeigt Dateiinhalt (raw)."""

# === Geschehnis Commands ===
@click.group()
def geschehnis(): pass

@geschehnis.command('create')
@click.argument('title')
@click.option('--category', '-c', required=True, help='Kategorie (Freitext)')
def geschehnis_create(title, category):
    """Erstellt neues Geschehnis."""

@geschehnis.command('list')
@click.option('--category', '-c', help='Filter nach Kategorie')
@click.option('--limit', '-l', default=10)
@click.option('--all', 'show_all', is_flag=True)
@click.option('--page', default=1)
@click.option('--include-archived', is_flag=True)
@click.option('--json', 'as_json', is_flag=True)
def geschehnis_list(category, limit, show_all, page, include_archived, as_json):
    """Listet Geschehnisse. Rich Table: Title | Datum | Kategorie | Pfad"""

@geschehnis.command('show')
@click.argument('path')
def geschehnis_show(path):
    """Zeigt Dateiinhalt (raw)."""

# === Daily Commands ===
@click.command()
@click.option('--date', '-d', help='Datum (YYYY-MM-DD, today, yesterday, etc.)')
def daily(date):
    """Gibt Pfad zur Daily Note aus (erstellt wenn noetig)."""

# === Frontmatter Commands ===
@click.group()
def frontmatter(): pass

@frontmatter.command('get')
@click.argument('path')
@click.argument('key')
def frontmatter_get(path, key):
    """Liest einzelnen Frontmatter-Wert."""

@frontmatter.command('set')
@click.argument('path')
@click.argument('updates', nargs=-1)  # key=value pairs
def frontmatter_set(path, updates):
    """Setzt Frontmatter-Werte. Nur schema-validierte Felder erlaubt."""

@frontmatter.command('show')
@click.argument('path')
@click.option('--json', 'as_json', is_flag=True)
def frontmatter_show(path, as_json):
    """Zeigt alle Frontmatter-Werte."""

# === Archive Command ===
@click.command()
@click.argument('path')
def archive(path):
    """Archiviert Datei nach _archiv/ (mit Timestamp-Suffix wenn noetig)."""
```

**Output-Formate:**
- **Rich Table:** Spalten je nach Dokumenttyp, farbige Status/Prioritaet
- **JSON:** Einzelnes Objekt mit `items`, `total`, `page`, `limit` Keys
- **Pagination-Footer:** "Seite 1 von 3 (25 Ergebnisse) - naechste: --page 2"

### Task 5: Integration in main.py

Erweitere `src/vault_tools/cli/main.py`:

```python
from vault_tools.cli.vault import todo, ereignis, geschehnis, daily, frontmatter, archive

cli.add_command(todo)
cli.add_command(ereignis)
cli.add_command(geschehnis)
cli.add_command(daily)
cli.add_command(frontmatter)
cli.add_command(archive)
```

### Task 6: Tests

**Dateipfad:** `tests/test_vault_ops.py`

```python
# Test Cases:

class TestSlugify:
    def test_umlauts_replaced(self)  # ä→ae, ö→oe, ü→ue
    def test_spaces_to_hyphens(self)
    def test_lowercase(self)
    def test_special_chars_removed(self)

class TestCreateTodo:
    def test_creates_file(self, tmp_vault)
    def test_frontmatter_correct(self, tmp_vault)
    def test_priority_default(self, tmp_vault)
    def test_due_date_optional(self, tmp_vault)

class TestCompleteTodo:
    def test_status_changes(self, tmp_vault, sample_todo)
    def test_erledigt_date_added(self, tmp_vault, sample_todo)

class TestReopenTodo:
    def test_status_changes_back(self, tmp_vault, completed_todo)
    def test_erledigt_date_removed(self, tmp_vault, completed_todo)

class TestArchive:
    def test_moves_to_archive(self, tmp_vault, sample_todo)
    def test_preserves_folder_structure(self, tmp_vault, sample_todo)
    def test_original_deleted(self, tmp_vault, sample_todo)

class TestListTodos:
    def test_list_all(self, tmp_vault_with_todos)
    def test_filter_status(self, tmp_vault_with_todos)
    def test_filter_priority(self, tmp_vault_with_todos)

class TestUpdateFrontmatter:
    def test_single_field(self, tmp_vault, sample_file)
    def test_multiple_fields(self, tmp_vault, sample_file)
    def test_preserves_content(self, tmp_vault, sample_file)
```

## Erfolgskriterien

- [ ] `vault-tools todo create "Test"` erstellt Todo mit korrektem Frontmatter
- [ ] `vault-tools todo complete path` setzt Status auf 'erledigt'
- [ ] `vault-tools archive path` verschiebt nach `_archiv/`
- [ ] Dateinamen werden korrekt slugified (ae, oe, ue)
- [ ] Alle Operationen funktionieren offline (ohne DB)
- [ ] `just check` passiert (format, lint, typecheck, tests)

## Reihenfolge

1. **templates.py** - Basis fuer Content-Generierung
2. **Jinja2 Templates** - Template-Dateien
3. **vault_ops.py** - Core-Logik, nutzt templates
4. **cli/vault.py** - CLI-Wrapper fuer vault_ops
5. **main.py Integration** - Commands registrieren
6. **Tests** - Validierung

## Dateien die erstellt werden

| Datei | Neu/Edit |
|-------|----------|
| `src/vault_tools/lib/templates.py` | Neu |
| `src/vault_tools/lib/vault_ops.py` | Neu |
| `src/vault_tools/cli/vault.py` | Neu |
| `src/vault_tools/cli/main.py` | Edit |
| `src/vault_tools/lib/__init__.py` | Edit (exports) |
| `templates/todo.md.j2` | Neu |
| `templates/ereignis.md.j2` | Neu |
| `templates/geschehnis.md.j2` | Neu |
| `templates/daily_note.md.j2` | Neu |
| `tests/test_vault_ops.py` | Neu |
| `tests/test_templates.py` | Neu |
