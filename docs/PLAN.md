# Plan: vault-tools

## Ziel

Implementierung eines CLI-Tools fuer Obsidian Vault Automatisierung mit semantischer Suche (BGE-M3 + pgvector), CRUD-Operationen und Morgennachricht-Generator.

## Spezifikation

Vollstaendige Spezifikation: [SPEC.md](./SPEC.md)

---

## Phase 0: Projekt-Setup ✅ COMPLETE

**Ziel:** Repository erstellen, Grundstruktur anlegen, Abhaengigkeiten installieren.

**Status:** Abgeschlossen am 2026-01-17

### Tasks

- [x] GitHub Repository erstellen (`vault-tools`, public) → https://github.com/Zorro909/vault-tools
- [x] Lokales Repo klonen nach `~/git/vault-tools`
- [x] `pyproject.toml` mit allen Abhaengigkeiten erstellen
- [x] `src/vault_tools/` Verzeichnisstruktur anlegen
- [x] `uv sync` ausfuehren
- [x] `.env.example` mit Datenbank-Variablen erstellen
- [x] `config/settings.yaml` mit Default-Werten erstellen
- [x] Basis-CLI mit Click einrichten (`vault-tools --help`)
- [x] pytest-Konfiguration einrichten
- [x] GitHub Actions fuer CI (lint, test) einrichten
- [x] **mypy strict mode** in pyproject.toml konfigurieren
- [x] **structlog** fuer Logging einrichten (`lib/logging.py`)
- [x] **Exception-Hierarchie** definieren (`lib/exceptions.py`)
- [x] **justfile** fuer Entwicklungs-Workflows erstellen (zusaetzlich)

**Erfolgskriterien:**
- [x] `uv run vault-tools --help` zeigt Hilfe
- [x] `uv run pytest` laeuft (9 Tests bestanden)
- [x] GitHub Repo existiert und ist erreichbar
- [x] `mypy src/` laeuft ohne Fehler
- [x] Logging mit `--verbose` Flag funktioniert
- [x] `just check` laeuft erfolgreich (format, lint, typecheck, test-cov)

### Learnings

1. **FlagEmbedding Dependency-Problem**: `FlagEmbedding>=1.0` hat transitive Abhaengigkeit auf `ir-datasets` → `lxml`, was System-Libraries (`libxml2-devel`, `libxslt-devel`) benoetigt.
   - **Loesung**: Stattdessen `sentence-transformers>=3.0` verwenden, das BGE-M3 direkt laden kann ohne die schweren FlagEmbedding-Dependencies.
   - **Auswirkung auf Phase 2**: `lib/embeddings.py` wird `sentence-transformers` statt `FlagEmbedding` nutzen.

2. **Ruff ARG001 fuer CLI-Stubs**: CLI-Funktionen haben viele unbenutzte Parameter (Stubs).
   - **Loesung**: `[tool.ruff.lint.per-file-ignores]` fuer `src/vault_tools/cli/*.py` konfiguriert.

3. **structlog Typing**: `structlog.get_logger()` gibt `Any` zurueck, was mypy strict nicht mag.
   - **Loesung**: Expliziter Typ-Annotation mit `structlog.typing.BindableLogger`.

---

## Phase 1: Parser & Datenmodelle ✅ COMPLETE

**Ziel:** Markdown-Dateien parsen, Frontmatter extrahieren, Datenmodelle mit Pydantic definieren.

**Status:** Abgeschlossen am 2026-01-17

### Tasks

- [x] `models/document.py` - Document Pydantic-Modell
- [x] `models/chunk.py` - Chunk Pydantic-Modell
- [x] `models/frontmatter.py` - Frontmatter-Schemas pro Dokumenttyp (Pydantic)
  - [x] `TodoFrontmatter`, `EreignisFrontmatter`, `GeschehnisFrontmatter`, `DailyNoteFrontmatter`
  - [x] Enum-Validierung (status, prioritaet)
  - [x] Datumsformat-Validierung
- [x] `lib/parser.py` - Markdown/Frontmatter Parser
  - [x] `parse_file(path) -> Document`
  - [x] `extract_frontmatter(content) -> dict`
  - [x] `extract_body(content) -> str`
  - [x] `extract_links(content) -> list[str]`
  - [x] `extract_sections(content) -> list[Section]`
  - [x] `remove_dataview(content) -> str`
  - [x] `count_tokens(text) -> int`
- [x] `lib/parser.py` - Auto-Repair Funktionen
  - [x] `repair_frontmatter(fm, doc_type) -> (dict, warnings)`
  - [x] Datumsformat-Korrektur
  - [x] Status-Normalisierung
  - [x] Fehlende Pflichtfelder mit Defaults fuellen
- [x] `lib/config.py` - Settings laden (YAML + Env) mit **Pydantic-Validierung**
  - [x] Vault-Pfad existiert
  - [x] DATABASE_URL ist gueltig (falls angegeben)
  - [x] Gewichtungen summieren zu 1.0
- [x] Tests fuer Parser schreiben

**Erfolgskriterien:**
- [x] `pytest tests/test_parser.py` - alle Tests gruen (76 Tests)
- [x] Parser kann alle Dateitypen im Fixture-Vault parsen
- [x] Auto-Repair korrigiert falsches Datumsformat
- [x] Dataview-Bloecke werden entfernt
- [x] Ungueltige Frontmatter wirft `ValidationError`
- [x] Config-Validierung meldet fehlenden Vault-Pfad
- [x] `mypy src/` laeuft ohne Fehler (strict mode)
- [x] `just check` laeuft erfolgreich (72% coverage)

---

## Phase 2: Datenbank & Embeddings ✅ COMPLETE

**Ziel:** pgvector-Schema mit Versionierung anlegen, BGE-M3 einbinden, transaktionssichere Embedding-Pipeline.

**Status:** Abgeschlossen am 2026-01-17

### Tasks

- [x] `lib/storage.py` - PostgreSQL/pgvector Abstraktion
  - [x] `connect() -> Connection`
  - [x] `is_available() -> bool`
  - [x] `init_schema()` - Tabellen anlegen
  - [x] `get_schema_version() -> int`
  - [x] `upsert_document(doc)`
  - [x] `upsert_chunks(chunks)`
  - [x] `delete_document(doc_id)`
  - [x] `get_document(doc_id)`
  - [x] **`upsert_document_atomic(doc, chunks)`** - Document + Chunks in einer Transaktion
  - [x] **`transaction()` Context-Manager** - fuer atomare Operationen
- [x] `lib/embeddings.py` - BGE-M3 Integration (via sentence-transformers)
  - [x] `load_model() -> SentenceTransformer` (lazy, cached)
  - [x] `embed_texts(texts) -> EmbeddingResult`
  - [x] `embed_query(query) -> EmbeddingResult`
  - [x] Retry-Logik bei Netzwerkfehlern
  - [x] Progress-Callback fuer Batch-Operationen
  - **Hinweis:** Verwendet `sentence-transformers` statt `FlagEmbedding` (siehe Phase 0 Learnings)
- [x] SQL-Schema mit Versionierung
  - [x] `sql/migrations/001_initial.sql` - Basis-Schema
  - [x] `schema_version` Tabelle
- [x] Tests fuer Storage und Embeddings

**Sparse-Vektor-Strategie:**
Sparse Embeddings (JSONB) werden **nur fuer Reranking** verwendet, nicht fuer primaere Suche.
Dense Embeddings (pgvector) sind der primaere Retrieval-Mechanismus.

**Erfolgskriterien:**
- [x] `pytest tests/test_storage.py` - alle Tests gruen (11 Tests)
- [x] Schema kann angelegt werden
- [x] Schema-Version wird korrekt verwaltet
- [x] Embeddings werden korrekt generiert (1024 Dim)
- [x] Graceful degradation wenn DB nicht erreichbar
- [x] Transaktionen: Bei Fehler werden keine Teil-Daten geschrieben
- [x] `mypy src/` laeuft ohne Fehler (strict mode)
- [x] `just check` laeuft erfolgreich (72% coverage)

---

## Phase 3: Index-Builder

**Ziel:** Vault scannen, Embeddings erstellen, in pgvector speichern.

### Tasks

- [ ] `lib/indexer.py` - Index-Logik
  - [ ] `build_index(folders, incremental)`
  - [ ] `index_document(path)`
  - [ ] `should_chunk_dual(doc) -> bool`
  - [ ] `create_chunks(doc) -> list[Chunk]`
  - [ ] `get_stats() -> IndexStats`
- [ ] `cli/index.py` - CLI-Kommandos
  - [ ] `vault-tools index build`
  - [ ] `vault-tools index build --incremental`
  - [ ] `vault-tools index build --folders X,Y`
  - [ ] `vault-tools index stats`
  - [ ] `vault-tools index clear`
- [ ] Progress-Bar mit Rich
- [ ] Tests fuer Indexer

**Erfolgskriterien:**
- [ ] `vault-tools index build` indexiert den Vault
- [ ] Inkrementelles Update erkennt geaenderte Dateien
- [ ] Duale Chunking-Strategie funktioniert (>400 Tokens)
- [ ] `vault-tools index stats` zeigt Statistiken

---

## Phase 4: Semantische Suche

**Ziel:** Hybrid-Suche (dense + sparse), Filter, Reranking, Similar-To.

### Tasks

- [ ] `lib/searcher.py` - Such-Logik
  - [ ] `SearchFilters` Datenklasse
  - [ ] `search(query, filters, limit) -> list[SearchResult]`
  - [ ] `search_similar(doc_path, limit) -> list[SearchResult]`
  - [ ] `search_hybrid(dense, sparse, filters)` - Hybrid-Retrieval
  - [ ] `rerank(results, query)` - Cross-Encoder Reranking
- [ ] `cli/search.py` - CLI-Kommandos
  - [ ] `vault-tools search "query"`
  - [ ] Filter: `--type`, `--status`, `--priority[-min/-max]`, `--date[-from/-to]`
  - [ ] `--similar-to path`
  - [ ] `--include-archived`
  - [ ] `--json` Output
  - [ ] `--limit N`
- [ ] Rich-Ausgabe fuer Suchergebnisse
- [ ] Tests fuer Searcher

**Erfolgskriterien:**
- [ ] `vault-tools search "Zahnarzt"` findet relevante Eintraege
- [ ] Filter funktionieren korrekt
- [ ] `--similar-to` findet aehnliche Dokumente
- [ ] `--json` gibt valides JSON aus
- [ ] Hybrid-Retrieval kombiniert dense + sparse

---

## Phase 5: Vault-Operationen (CRUD)

**Ziel:** Todos, Ereignisse, Geschehnisse erstellen/bearbeiten/archivieren.

### Tasks

- [ ] `lib/vault_ops.py` - CRUD-Logik
  - [ ] `slugify(text) -> str` - Dateinamen
  - [ ] `create_todo(title, priority, due, ...)`
  - [ ] `create_ereignis(title, date, time, location, ...)`
  - [ ] `create_geschehnis(title, category, ...)`
  - [ ] `get_or_create_daily_note(date)`
  - [ ] `complete_todo(path)`
  - [ ] `reopen_todo(path)`
  - [ ] `update_frontmatter(path, updates)`
  - [ ] `archive_file(path) -> Path`
  - [ ] `list_todos(filters) -> list[Document]`
  - [ ] `list_ereignisse(date_range)`
- [ ] `lib/templates.py` - Jinja2 Templates
- [ ] `cli/vault.py` - CLI-Kommandos
  - [ ] `vault-tools todo create/list/complete/reopen/show`
  - [ ] `vault-tools ereignis create/list/show`
  - [ ] `vault-tools geschehnis create/list/show`
  - [ ] `vault-tools daily [--date]`
  - [ ] `vault-tools frontmatter get/set/show`
  - [ ] `vault-tools archive <path>`
- [ ] Templates fuer alle Dokumenttypen
- [ ] Tests fuer Vault-Ops

**Erfolgskriterien:**
- [ ] `vault-tools todo create "Test"` erstellt Todo
- [ ] Dateinamen werden korrekt slugified (ae, oe, ue)
- [ ] `vault-tools archive` verschiebt nach `_archiv/`
- [ ] Alle CRUD-Operationen funktionieren offline (ohne DB)

---

## Phase 6: Morgennachricht

**Ziel:** Personalisierte Morgenuebersicht basierend auf Vault-Daten.

### Tasks

- [ ] `lib/morning.py` - Morgennachricht-Logik
  - [ ] `generate_greeting(date) -> str`
  - [ ] `get_todays_events(date) -> list[Event]`
  - [ ] `get_improvement_tips(days) -> list[str]`
  - [ ] `get_recent_successes(days) -> SuccessData`
  - [ ] `get_forgotten_todos() -> list[Todo]`
  - [ ] `get_overdue_todos(date) -> list[Todo]`
  - [ ] `get_weekly_summary() -> WeeklySummary`
  - [ ] `get_rotation_sections(weekday) -> list[str]`
  - [ ] `generate_message(date) -> str`
- [ ] `cli/morning.py` - CLI-Kommandos
  - [ ] `vault-tools morning`
  - [ ] `vault-tools morning --date YYYY-MM-DD`
  - [ ] `vault-tools morning --json`
  - [ ] `vault-tools morning --sections X,Y,Z`
  - [ ] `vault-tools morning --output file.md`
- [ ] Tests fuer Morning

**Erfolgskriterien:**
- [ ] `vault-tools morning` generiert Nachricht fuer heute
- [ ] Rotationsplan wird korrekt angewendet
- [ ] Gewohnheits-Streaks werden erkannt
- [ ] Ueberfaellige Todos werden angezeigt
- [ ] `--json` gibt strukturierte Daten aus

---

## Zusammenfassung

| Phase | Beschreibung | Abhaengigkeit | Status |
|-------|--------------|---------------|--------|
| 0 | Projekt-Setup | - | ✅ Complete |
| 1 | Parser & Datenmodelle | Phase 0 | ✅ Complete |
| 2 | Datenbank & Embeddings | Phase 1 | ✅ Complete |
| 3 | Index-Builder | Phase 2 | ⏳ Next |
| 4 | Semantische Suche | Phase 3 | Pending |
| 5 | Vault-Operationen | Phase 1 | Pending |
| 6 | Morgennachricht | Phase 5 | Pending |

**Hinweis:** Phase 5 kann parallel zu Phase 3+4 entwickelt werden, da sie nur Phase 1 benoetigt.

---

## Risiken (Pre-Mortem)

### Tigers (Bekannte Risiken)

1. **BGE-M3 Modellgroesse** (MEDIUM)
   - ~2GB Download beim ersten Start
   - Mitigation: Lazy Loading, Progress-Anzeige, Cache-Pfad dokumentieren
   - Mitigation: Retry-Logik bei Netzwerkfehlern, klare Fehlermeldungen

2. **pgvector Performance** (LOW)
   - Bei grossem Vault (>10k Dokumente) koennte ivfflat langsam werden
   - Mitigation: HNSW-Index als Alternative vorbereiten

3. **Token-Zaehlung Genauigkeit** (LOW)
   - BGE-M3 Tokenizer vs. einfache Approximation
   - Mitigation: Konservative Schaetzung (Zeichen/4), spaeter exakter Tokenizer

4. **Index-Korruption bei Fehlern** (HIGH)
   - Partiell geschriebene Daten bei Crash
   - Mitigation: Transaktionen fuer Document + Chunks (siehe Phase 2)

5. **Schema-Aenderungen** (HIGH)
   - Keine Migration-Strategie fuer zukuenftige Schema-Updates
   - Mitigation: schema_version Tabelle + Migrations-Verzeichnis (siehe Phase 2)

### Elephants (Unausgesprochene Bedenken)

1. **Sparse Embedding Format** (LOW - ENTSCHAERFT)
   - BGE-M3's sparse output als JSONB speichern
   - **Entscheidung:** Sparse nur fuer Reranking, nicht fuer primaere Suche
   - Dense Embeddings (pgvector) sind primaerer Retrieval-Mechanismus
   - Falls Performance-Problem: auf separate Tabelle umstellen

2. **Cross-Encoder Reranking Latenz** (MEDIUM)
   - Kann bei vielen Ergebnissen langsam sein
   - Mitigation: Nur Top-50 reranken, optional machen (`--no-rerank`)

### Mitigierte Risiken (durch Review identifiziert)

1. **Keine Error-Handling-Strategie** → Exception-Hierarchie in Phase 0
2. **Keine Type-Validierung** → Pydantic-Modelle in Phase 1
3. **Keine Logging-Strategie** → structlog in Phase 0
4. **Keine Config-Validierung** → Pydantic-Settings in Phase 1

---

## Naechste Schritte

1. ~~User reviewed diesen Plan~~ ✅
2. ~~`/implement_plan thoughts/shared/plans/PLAN-vault-tools.md` ausfuehren~~ ✅
3. ~~Mit Phase 0 (Projekt-Setup) beginnen~~ ✅ Abgeschlossen
4. ~~Phase 1 (Parser & Datenmodelle) implementieren~~ ✅ Abgeschlossen
5. ~~Phase 2 (Datenbank & Embeddings) implementieren~~ ✅ Abgeschlossen
6. **AKTUELL:** Phase 3 (Index-Builder) implementieren
7. Phase 4 (Semantische Suche) ODER Phase 5 (Vault-Ops) parallel
