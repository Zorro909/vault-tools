# Spezifikation: vault-tools

## Projektueberblick

**Beschreibung:** CLI-Tool fuer Automatisierung eines Obsidian Daily Notes Vault mit semantischer Suche, CRUD-Operationen und Morgennachricht-Generator.

**Repository:** `~/git/vault-tools` (public GitHub)
**Ziel-Vault:** `~/git/daily-notes`

---

## Technische Entscheidungen

| Bereich | Entscheidung | Begruendung |
|---------|--------------|-------------|
| Sprache | Python 3.14+ | Beste NLP/Embedding-Bibliotheken |
| Package Manager | uv | Schnell, modern, lockfile |
| CLI-Framework | Click | Bewaehrt, gute Doku |
| Embedding-Modell | BAAI/bge-m3 | SOTA multilingual, hybrid retrieval, MIT |
| Vektordatenbank | pgvector | Bestehende PostgreSQL-Instanz vorhanden |
| Config | YAML + Env | Flexibel, Secrets in Env |
| Testing | pytest + Fixtures | Standard, reproduzierbar |
| Output | Rich + JSON | Interaktiv + Automatisierung |

---

## Architektur

### Projektstruktur

```
vault-tools/
├── pyproject.toml
├── uv.lock
├── README.md
├── .env.example
├── config/
│   └── settings.yaml
├── src/
│   └── vault_tools/
│       ├── __init__.py
│       ├── cli/
│       │   ├── __init__.py
│       │   ├── main.py           # Entry-point, Click group
│       │   ├── index.py          # vault-tools index ...
│       │   ├── search.py         # vault-tools search ...
│       │   ├── vault.py          # vault-tools todo/ereignis/...
│       │   └── morning.py        # vault-tools morning ...
│       ├── lib/
│       │   ├── __init__.py
│       │   ├── config.py         # Settings-Laden
│       │   ├── parser.py         # Markdown/Frontmatter
│       │   ├── embeddings.py     # BGE-M3 Integration
│       │   ├── storage.py        # pgvector Abstraktion
│       │   ├── indexer.py        # Index-Logik
│       │   ├── searcher.py       # Such-Logik
│       │   ├── vault_ops.py      # CRUD-Operationen
│       │   ├── morning.py        # Morgennachricht-Logik
│       │   └── templates.py      # Jinja2 Templates
│       └── models/
│           ├── __init__.py
│           ├── document.py       # Document-Datenklasse
│           └── chunk.py          # Chunk-Datenklasse
├── templates/
│   ├── daily_note.md.j2
│   ├── todo.md.j2
│   ├── ereignis.md.j2
│   └── geschehnis.md.j2
└── tests/
    ├── conftest.py
    ├── fixtures/
    │   └── vault/                # Test-Vault
    │       ├── taegliche-notizen/
    │       ├── todos/
    │       ├── ereignisse/
    │       └── geschehnisse/
    ├── test_parser.py
    ├── test_indexer.py
    ├── test_searcher.py
    ├── test_vault_ops.py
    └── test_morning.py
```

### Datenbank-Schema (pgvector)

```sql
-- Extension aktivieren
CREATE EXTENSION IF NOT EXISTS vector;

-- Schema-Versionierung (fuer Migrationen)
CREATE TABLE schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TIMESTAMPTZ DEFAULT NOW(),
    description TEXT
);
INSERT INTO schema_version VALUES (1, NOW(), 'Initial schema');

-- Dokumente
CREATE TABLE documents (
    id TEXT PRIMARY KEY,                    -- z.B. "todos/aufgabe"
    path TEXT NOT NULL UNIQUE,              -- Relativer Pfad
    doc_type TEXT NOT NULL,                 -- todo|ereignis|geschehnis|taegliche-notiz
    title TEXT NOT NULL,
    content TEXT NOT NULL,                  -- Volltext (ohne Dataview)
    frontmatter JSONB,
    links TEXT[],                           -- Wikilinks
    token_count INTEGER,
    file_mtime TIMESTAMPTZ,                 -- Fuer inkrementelles Indexieren
    indexed_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Chunks (fuer duale Strategie)
CREATE TABLE chunks (
    id SERIAL PRIMARY KEY,
    document_id TEXT REFERENCES documents(id) ON DELETE CASCADE,
    chunk_type TEXT NOT NULL,               -- document|section
    section_heading TEXT,                   -- z.B. "## Morgendliche Reflexion"
    content TEXT NOT NULL,
    embedding vector(1024),                 -- BGE-M3 dense
    sparse_embedding JSONB,                 -- BGE-M3 sparse (nur fuer Reranking)
    token_count INTEGER,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indizes
CREATE INDEX idx_documents_type ON documents(doc_type);
CREATE INDEX idx_documents_frontmatter ON documents USING GIN(frontmatter);
CREATE INDEX idx_chunks_document ON chunks(document_id);
CREATE INDEX idx_chunks_embedding ON chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
```

**Sparse-Vektor-Strategie:** `sparse_embedding` wird nur fuer Reranking nach Dense-Retrieval verwendet, nicht fuer primaere Suche. Dies vermeidet Performance-Probleme bei grossen Vaults.

---

## CLI-Kommandos

### Index-Kommandos

```bash
# Vollstaendiger Index-Aufbau
vault-tools index build

# Inkrementelles Update (nur geaenderte)
vault-tools index build --incremental

# Nur bestimmte Ordner
vault-tools index build --folders todos,ereignisse

# Index-Statistiken
vault-tools index stats

# Index loeschen
vault-tools index clear
```

### Such-Kommandos

```bash
# Einfache Suche
vault-tools search "Wann war der Zahnarzt?"

# Mit Filtern
vault-tools search "Aufgaben" --type todo --status offen
vault-tools search "Meeting" --type ereignis --date-from 2026-01-01

# Prioritaets-Filter (exakt, min, max)
vault-tools search "wichtig" --priority hoch
vault-tools search "aufgaben" --priority-min mittel

# Datums-Filter
vault-tools search "besuch" --date 2026-01-15
vault-tools search "termine" --date-from 2026-01-01 --date-to 2026-01-31

# Mehr Ergebnisse
vault-tools search "Sport" --limit 20

# Aehnliche Dokumente finden
vault-tools search --similar-to todos/aufgabe.md

# JSON-Ausgabe (fuer Automatisierung)
vault-tools search "query" --json

# Archivierte einschliessen
vault-tools search "alte aufgaben" --include-archived
```

### Vault-Operationen

```bash
# === TODOS ===
vault-tools todo create "Steuererklaerung" --priority hoch --due 2026-02-28
vault-tools todo list --status offen
vault-tools todo list --json  # Fuer Piping
vault-tools todo complete todos/steuererklaerung.md
vault-tools todo reopen todos/steuererklaerung.md
vault-tools todo show todos/steuererklaerung.md

# === EREIGNISSE ===
vault-tools ereignis create "Zahnarzt" --date 2026-01-20 --time 14:30 --location "Praxis Dr. Mueller"
vault-tools ereignis list --from today --to +7d
vault-tools ereignis show ereignisse/2026-01-20-zahnarzt.md

# === GESCHEHNISSE ===
vault-tools geschehnis create "Projekt abgeschlossen" --category Arbeit
vault-tools geschehnis list --category Arbeit
vault-tools geschehnis show geschehnisse/2026-01-17-projekt-abgeschlossen.md

# === TAEGLICHE NOTIZEN ===
vault-tools daily                    # Heute oeffnen/erstellen
vault-tools daily --date 2026-01-15  # Bestimmtes Datum
vault-tools daily show 2026-01-15    # Anzeigen

# === FRONTMATTER ===
vault-tools frontmatter set todos/aufgabe.md status=erledigt
vault-tools frontmatter get todos/aufgabe.md status
vault-tools frontmatter show todos/aufgabe.md

# === ARCHIVIEREN ===
vault-tools archive todos/alte-aufgabe.md  # -> _archiv/todos/...
```

### Morgennachricht

```bash
# Nachricht fuer heute (stdout)
vault-tools morning

# Fuer bestimmtes Datum
vault-tools morning --date 2026-01-20

# Als Datei speichern
vault-tools morning --output nachricht.md

# JSON-Ausgabe
vault-tools morning --json

# Nur bestimmte Bausteine
vault-tools morning --sections greeting,events,overdue
```

---

## Frontmatter-Schemas

### todos/

```yaml
status: offen | erledigt
prioritaet: hoch | mittel | niedrig
faellig: YYYY-MM-DD
erstellt: YYYY-MM-DD
erledigt: YYYY-MM-DD  # optional
```

### ereignisse/

```yaml
datum: YYYY-MM-DD
uhrzeit: "HH:MM"
ort: string
erstellt: YYYY-MM-DD
```

### geschehnisse/

```yaml
datum: YYYY-MM-DD
kategorie: string
```

### taegliche-notizen/

```yaml
datum: YYYY-MM-DD
wochentag: string
stimmung: 1-5 (optional)
energie: 1-5 (optional)
gewohnheiten:
  sport: boolean
  lesen: boolean
  meditation: boolean
  wasser: boolean
```

---

## Konfiguration

### config/settings.yaml

```yaml
vault:
  path: /var/home/zorro/git/daily-notes
  folders:
    todos: todos
    ereignisse: ereignisse
    geschehnisse: geschehnisse
    daily: taegliche-notizen
    templates: vorlagen
    archive: _archiv
  exclude:
    - uebersichten
    - vorlagen

database:
  # Aus DATABASE_URL env oder explizit
  host: localhost
  port: 5432
  database: vault_tools
  user: ${PGUSER}
  password: ${PGPASSWORD}

embedding:
  model: BAAI/bge-m3
  device: auto  # cpu | cuda | mps
  batch_size: 32

index:
  chunk_threshold: 400  # Tokens fuer duale Strategie

search:
  default_limit: 10
  min_score: 0.3
  rerank_top_k: 50  # Wieviele vor Reranking
  dense_weight: 0.7
  sparse_weight: 0.3

morning:
  days_lookback: 7
  max_forgotten_todos: 3
```

### Environment Variables

```bash
# .env
DATABASE_URL=postgresql://user:pass@localhost:5432/vault_tools
# oder einzeln:
PGHOST=localhost
PGPORT=5432
PGDATABASE=vault_tools
PGUSER=vault_user
PGPASSWORD=secret
```

---

## Fehlerbehandlung

### Exception-Hierarchie

```python
class VaultToolsError(Exception):
    """Basis-Exception fuer alle vault-tools Fehler."""
    pass

class ParseError(VaultToolsError):
    """Fehler beim Parsen einer Markdown-Datei."""
    pass

class ValidationError(VaultToolsError):
    """Fehler bei Datenvalidierung (Frontmatter, Config)."""
    pass

class EmbeddingError(VaultToolsError):
    """Fehler bei Embedding-Generierung."""
    pass

class StorageError(VaultToolsError):
    """Fehler bei Datenbankoperationen."""
    pass

class ConfigError(VaultToolsError):
    """Fehler bei Konfiguration."""
    pass
```

### Error-Handling-Policy

| Fehlertyp | Verhalten |
|-----------|-----------|
| Ungueltige Frontmatter | Auto-Repair versuchen, Warning loggen, fortfahren |
| Malformed YAML | `ParseError` werfen, Datei ueberspringen |
| DB nicht erreichbar | Graceful Degradation (siehe unten) |
| Embedding-Fehler | Retry (3x), dann `EmbeddingError` |
| Batch-Indexierung | Fehlerhafte Dateien ueberspringen, am Ende Report |
| Config ungueltig | `ConfigError` beim Start, Programm beenden |

### Graceful Degradation

**Offline verfuegbar:**
- `vault-tools todo create/complete/list`
- `vault-tools ereignis create/list`
- `vault-tools geschehnis create`
- `vault-tools daily`
- `vault-tools frontmatter`
- `vault-tools archive`

**Benoetigt Datenbank:**
- `vault-tools index build/stats/clear`
- `vault-tools search`
- `vault-tools morning` (teilweise)

---

## Morning Message Rotationsplan

| Tag | Bausteine |
|-----|-----------|
| Mo | greeting, events, improvement, todo_reminder, overdue |
| Di | greeting, events, successes, overdue |
| Mi | greeting, events, improvement, overdue |
| Do | greeting, events, successes, todo_reminder, overdue |
| Fr | greeting, events, improvement, overdue |
| Sa | greeting, events, successes, overdue |
| So | greeting, events, weekly_summary, overdue |

---

## Entscheidungen

| Frage | Entscheidung |
|-------|--------------|
| Einzelnes CLI oder separate Skripte? | Einzelnes CLI mit Subkommandos |
| Python-Version? | 3.14+ mit uv |
| Packaging? | Installierbares Package |
| Watchdog? | Spaeter (erst manuell) |
| Chunk-Strategie? | Dual ab 400 Tokens |
| Archiviert durchsuchen? | Default nein, mit Filter ja |
| Loeschen? | Archivieren in `_archiv/` |
| Versand Morgennachricht? | Extern (kein Kanal) |
| Embedding-Modell? | BAAI/bge-m3 (via sentence-transformers) |
| Vektordatenbank? | pgvector |
| LLM fuer Morgen? | Nein, regelbasiert |
