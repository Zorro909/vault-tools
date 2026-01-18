# Plan: vault-tools

## Ziel

Implementierung eines CLI-Tools fuer Obsidian Vault Automatisierung mit semantischer Suche (BGE-M3 + pgvector), CRUD-Operationen und Morgennachricht-Generator.

## Spezifikation

Vollstaendige Spezifikation: [SPEC.md](./SPEC.md)

---

## Abgeschlossene Phasen (0-4) - Zusammenfassung

**Abgeschlossen am:** 2026-01-17 | **Test-Coverage:** 68% | **Tests:** 155+

### Implementierte Komponenten

| Modul | Beschreibung |
|-------|--------------|
| `cli/main.py` | Click CLI Entry-point mit `--verbose` Flag |
| `cli/index.py` | Index-Kommandos: `build`, `stats`, `clear` |
| `models/` | Pydantic-Modelle: Document, Chunk, Frontmatter-Schemas |
| `lib/parser.py` | Markdown-Parser mit Auto-Repair (Datum, Status, Defaults) |
| `lib/config.py` | YAML + Env Config mit Pydantic-Validierung |
| `lib/storage.py` | pgvector-Abstraktion mit Transaktionen |
| `lib/embeddings.py` | BGE-M3 via sentence-transformers (1024 Dim) |
| `lib/indexer.py` | Vault-Scanner mit dualem Chunking (>400 Tokens) |
| `lib/searcher.py` | Hybrid-Suche (dense 0.7 + sparse 0.3), Reranking |
| `lib/logging.py` | structlog-basiertes Logging |
| `lib/exceptions.py` | Exception-Hierarchie (VaultToolsError) |

### Architektur-Entscheidungen

- **BGE-M3 via sentence-transformers** statt FlagEmbedding (vermeidet lxml/System-Library-Dependencies)
- **Sparse Embeddings nur fuer Reranking**, Dense (pgvector) fuer primaere Suche
- **Transaktionen** fuer atomare Document+Chunks-Operationen
- **Schema-Versionierung** via `schema_version` Tabelle

### Key Learnings

1. **FlagEmbedding vermeiden** - transitive Dependencies auf `ir-datasets` → `lxml` erfordern System-Libraries
2. **structlog Typing** - `structlog.typing.BindableLogger` fuer mypy strict
3. **Ruff per-file-ignores** - `ARG001` fuer CLI-Stubs in `cli/*.py`

### CLI-Kommandos (verfuegbar)

```bash
vault-tools --help
vault-tools index build [--incremental] [--folders X,Y]
vault-tools index stats
vault-tools index clear
vault-tools search "query" [--type X] [--status X] [--json] [--similar-to path]
```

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
| 3 | Index-Builder | Phase 2 | ✅ Complete |
| 4 | Semantische Suche | Phase 3 | ✅ Complete |
| 5 | Vault-Operationen | Phase 1 | ⏳ Next |
| 6 | Morgennachricht | Phase 5 | Pending |

**Hinweis:** Phase 5 kann parallel zu Phase 4 entwickelt werden, da sie nur Phase 1 benoetigt.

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

1. **AKTUELL:** Phase 5 (Vault-Operationen / CRUD)
2. **DANACH:** Phase 6 (Morgennachricht)
