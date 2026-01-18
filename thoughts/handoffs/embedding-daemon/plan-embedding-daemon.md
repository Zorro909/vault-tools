---
date: 2026-01-18T16:35:00+01:00
type: plan
status: complete
plan_file: thoughts/shared/plans/PLAN-embedding-daemon.md
---

# Plan Handoff: Lazy-Loaded Embedding Daemon

## Summary

Created refined implementation plan for a background embedding daemon that eliminates the ~2GB BGE-M3 model reload cost on every CLI invocation. All design decisions have been clarified through user interview.

## Plan Created

`thoughts/shared/plans/PLAN-embedding-daemon.md`

## Key Technical Decisions (Refined)

| Area | Decision | Rationale |
|------|----------|-----------|
| **IPC** | Unix domain socket | Fast, local-only, secure |
| **Serialization** | MessagePack binary | Efficient for medium vaults (100-1000 docs) |
| **Versioning** | SHA256 of `.py` files only | Simple, covers code changes |
| **Race Prevention** | flock() on PID file | Prevents concurrent startup |
| **Logging** | stderr → file after fork | Logs at `~/.cache/vault-tools/daemon.log` |
| **Concurrency** | Sequential with queue | Predictable GPU memory |
| **Fallback** | On daemon errors, warn user | Version mismatch triggers restart instead |
| **Timeouts** | Configurable global (5 min default) | Single `request_timeout` in settings |
| **Idle Timer** | Reset on any completed request | Ping counts as activity |
| **Startup Wait** | Configurable (30s default) | `startup_timeout` in settings |
| **Auto-start** | Yes, transparent | First embedding call starts daemon |
| **Bypass** | Config only | `daemon.enabled: false`, no CLI flag |
| **Socket Perms** | 0600 (user-only) | Secure for single-user |
| **Stale PID** | Auto-cleanup | Check if alive, remove if dead |
| **Testing** | Mock embedding model | No 2GB download in CI |

## Task Overview (10 Tasks)

1. **Add MessagePack Dependency** - `msgpack>=1.0` in pyproject.toml
2. **Create Versioning Module** - `version_hash.py` with `compute_code_hash()`
3. **Add Daemon Configuration** - `DaemonConfig` with timeouts and paths
4. **Add DaemonError Exception** - Error hierarchy for daemon failures
5. **Create Daemon Server Module** - `daemon.py` with `EmbeddingDaemon` class
6. **Create Client Module** - `daemon_client.py` with connection/fallback logic
7. **Update Embeddings** - Add daemon routing with graceful fallback
8. **Add CLI Commands** - `daemon start|stop|status|restart`
9. **Update Exports** - Export new modules from `lib/__init__.py`
10. **Write Tests** - Mock-based tests for IPC, lifecycle, client

## Configuration Schema

```yaml
daemon:
  enabled: true
  idle_timeout: 1800        # 30 minutes
  request_timeout: 300      # 5 minutes
  startup_timeout: 30       # seconds
  socket_path: null         # auto-detect
  log_path: null            # ~/.cache/vault-tools/daemon.log
```

## New Dependencies

- `msgpack>=1.0` - Binary serialization for numpy arrays

## Research Findings

- Current embedding uses module-level `_model` cache (`embeddings.py:35`)
- Two entry points: `embed_texts()` and `embed_query()`
- Config uses Pydantic with YAML + env var merging
- Existing retry logic can be reused for daemon connection

## Assumptions Made

- **XDG_RUNTIME_DIR available** - Falls back to `/tmp/vault-tools-embedding-$UID.sock`
- **flock() works** - Requires local filesystem (not NFS)
- **Single user per machine** - No multi-tenant considerations

## For Next Steps

- User should review plan at: `thoughts/shared/plans/PLAN-embedding-daemon.md`
- After approval, run `/implement_plan thoughts/shared/plans/PLAN-embedding-daemon.md`
- Consider running `/premortem deep` before implementation to catch additional risks
