# Plan: Lazy-Loaded Embedding Daemon with File-Hash Versioning

## Goal

Implement a background embedding daemon that:
1. Starts lazily (auto-start) on first embedding-related CLI call
2. Stays alive for 30 minutes of inactivity (configurable idle timeout)
3. Uses file-hash-based versioning (SHA256 of `.py` files) to detect code changes
4. Automatically terminates and restarts when a newer client version connects

This eliminates the ~2GB BGE-M3 model reload cost on every CLI invocation.

## Technical Choices

| Decision | Choice | Rationale |
|----------|--------|-----------|
| **IPC Method** | Unix domain socket | Fast, local-only, no TCP overhead |
| **Protocol** | MessagePack over socket | Binary format for efficient numpy array transfer |
| **Versioning** | SHA256 of `.py` files only | Simple, fast, covers code changes |
| **Startup Concurrency** | File lock (flock) on PID file | Prevents race conditions on simultaneous starts |
| **Logging** | stderr until daemonized, then file | Easy to inspect at `~/.cache/vault-tools/daemon.log` |
| **Serialization** | MessagePack binary | Efficient for medium vaults (100-1000 docs, batches of 100-500) |
| **Fallback Trigger** | Daemon errors (not version mismatch) | Version mismatch triggers restart, not fallback |
| **Fallback UX** | Warning message to stderr | User knows why first invocation is slow |
| **Request Timeout** | Configurable global (default 5 min) | Single timeout in settings.yaml |
| **Concurrency Model** | Sequential with queue | Predictable GPU memory, no batching conflicts |
| **CLI Safety** | No confirmation needed | Fast workflow for stop/restart |
| **Idle Measurement** | Since last request completed | Ping counts as activity |
| **CI Testing** | Mock embedding model | Tests IPC, not model quality |
| **Bypass Mechanism** | Config only (`daemon.enabled=false`) | No CLI flag needed |
| **Stale PID** | Auto-cleanup and restart | Check if PID alive, remove if dead |
| **Config Reload** | No hot-reload | Change config → restart daemon |
| **Socket Permissions** | User-only (0600) | Secure for single-user systems |
| **Status Output** | Detailed stats | PID, version, uptime, memory, requests served |
| **Startup Wait** | Configurable (default 30s) | Model load can take 10-20s |
| **Auto-start** | Yes, on first embedding call | Best UX, transparent to user |

## Current State Analysis

### Key Files:

- `src/vault_tools/lib/embeddings.py` - Current embedding implementation with module-level `_model` cache
- `src/vault_tools/cli/main.py` - CLI entry point, `search` command uses `embed_query()`
- `src/vault_tools/cli/index.py` - `index build` command uses `embed_texts()`
- `src/vault_tools/lib/config.py` - Settings management with Pydantic
- `src/vault_tools/lib/exceptions.py` - Exception hierarchy (all inherit from `VaultToolsError`)

### Current Flow:

```
CLI invocation → load_model() (2GB download/load) → embed_* → exit (model unloaded)
```

### Target Flow:

```
CLI invocation → connect to daemon (or auto-start if not running)
              → daemon has model already loaded
              → send embed request via MessagePack
              → receive result
              → exit (model stays in daemon)
```

## Tasks

### Task 1: Add MessagePack Dependency

Add `msgpack` to project dependencies.

- [ ] Add `msgpack>=1.0` to `pyproject.toml` dependencies

**Files to modify:**
- `pyproject.toml`

### Task 2: Create Versioning Module

Create `src/vault_tools/lib/version_hash.py` to compute a deterministic hash of installed code.

- [ ] Implement `compute_code_hash()` that:
  - Finds the installed `vault_tools` package directory via `importlib.util.find_spec()`
  - **Uses `spec.submodule_search_locations[0]` primarily**, falls back to `Path(spec.origin).parent`
  - Collects all `.py` files recursively (excludes `__pycache__`)
  - Sorts filenames for determinism
  - Computes SHA256 of (relative_path + file_content) for each file
  - Returns first 16 chars of hex digest
- [ ] Cache the hash at module level (`_cached_hash`) - computed once per process
- [ ] Add `get_code_version() -> str` function for external use

**Files to create:**
- `src/vault_tools/lib/version_hash.py`

### Task 3: Add Daemon Configuration

Extend config to support daemon settings.

- [ ] Add `DaemonConfig` to `config.py`:
  ```python
  class DaemonConfig(BaseModel):
      enabled: bool = True
      idle_timeout: int = 1800  # 30 minutes in seconds
      request_timeout: int = 300  # 5 minutes in seconds
      startup_timeout: int = 30  # seconds to wait for daemon to start
      socket_path: str | None = None  # auto-detect if None
      log_path: str | None = None  # auto-detect if None (~/.cache/vault-tools/daemon.log)
  ```
- [ ] Add `daemon: DaemonConfig = Field(default_factory=DaemonConfig)` to `Settings`
- [ ] Update `config/settings.yaml` with daemon section and defaults

**Files to modify:**
- `src/vault_tools/lib/config.py`
- `config/settings.yaml`

### Task 4: Add DaemonError Exception

Add exception for daemon-specific errors.

- [ ] **Rename existing `IndexError` to `IndexingError`** (shadows Python built-in)
  - Update all imports in codebase that use `IndexError` from exceptions
- [ ] Add `DaemonError(VaultToolsError)` class to exceptions.py
- [ ] Add `DaemonConnectionError(DaemonError)` for connection failures
- [ ] Add `DaemonVersionMismatchError(DaemonError)` for version conflicts

**Files to modify:**
- `src/vault_tools/lib/exceptions.py`
- `src/vault_tools/lib/__init__.py` (update IndexError → IndexingError export)
- Any files importing `IndexError` from exceptions (search codebase)

### Task 5: Create Daemon Server Module

Create `src/vault_tools/lib/daemon.py` with the embedding server implementation.

- [ ] Implement path helpers:
  - `get_socket_path(settings)` - Returns `$XDG_RUNTIME_DIR/vault-tools-embedding.sock` or `/tmp/vault-tools-embedding-$UID.sock`
  - `get_pid_path(settings)` - Returns `~/.cache/vault-tools/daemon.pid`
  - `get_log_path(settings)` - Returns `~/.cache/vault-tools/daemon.log`
- [ ] Implement `EmbeddingDaemon` class:
  - Unix socket server with `socket.AF_UNIX`
  - PID file management with `flock()` for startup synchronization
  - Idle timeout tracking (reset on any completed request)
  - Request queue for sequential processing
  - Socket permissions 0600 (user-only)
- [ ] MessagePack RPC protocol with methods:
  - `embed_texts(texts, batch_size, device)` → returns `{dense: bytes, sparse: [...]}`
  - `embed_query(query, device)` → returns `{dense: bytes, sparse: [...]}`
  - `ping()` → returns `{version: "...", uptime: ..., requests_served: ..., memory_rss: ...}`
  - `shutdown()` → graceful shutdown
- [ ] Implement `daemonize()` function:
  - Double-fork pattern (fork → setsid → fork)
  - Close stdin/stdout/stderr
  - Redirect to log file
  - Write PID file
- [ ] Signal handlers:
  - SIGTERM → graceful shutdown (finish current request, then exit)
  - SIGINT → graceful shutdown
- [ ] Implement stale PID detection:
  - On startup, check if PID file exists
  - If exists, check if process is alive (`os.kill(pid, 0)`)
  - If dead, remove stale PID and socket files

**Files to create:**
- `src/vault_tools/lib/daemon.py`

### Task 6: Create Daemon Client Module

Create `src/vault_tools/lib/daemon_client.py` with the client-side logic.

- [ ] Implement `DaemonClient` class:
  - Connect to Unix socket with configurable timeout
  - Send MessagePack RPC requests
  - Handle version mismatch (request `shutdown()`, wait, start new daemon)
  - Request timeout handling (configurable global timeout)
- [ ] Implement `ensure_daemon(settings) -> bool`:
  - Check if daemon is running (PID file exists + socket ping succeeds)
  - If not running and `daemon.enabled`, start it (call `daemonize()`)
  - If running but wrong version:
    - Send `shutdown()` request
    - Wait for process to exit (poll PID)
    - Start new daemon
  - Use `flock()` to prevent concurrent startup race
  - Return True if daemon ready, False if should fall back
- [ ] Implement `embed_texts_via_daemon()`:
  - Same signature as `embeddings.embed_texts()`
  - Calls `ensure_daemon()`
  - Sends RPC request
  - Deserializes numpy arrays from MessagePack bytes
  - On any error: log warning, raise `DaemonError`
- [ ] Implement `embed_query_via_daemon()`:
  - Same signature as `embeddings.embed_query()`
  - Same pattern as above

**Files to create:**
- `src/vault_tools/lib/daemon_client.py`

### Task 7: Update Embedding Module

Modify `src/vault_tools/lib/embeddings.py` to optionally use the daemon.

- [ ] Add `_try_daemon_embed_texts()` internal function:
  - Try `embed_texts_via_daemon()`
  - On success, return result
  - On `DaemonError`, log warning to stderr, return None
- [ ] Add `_try_daemon_embed_query()` internal function:
  - Same pattern
- [ ] Modify `embed_texts()`:
  - Load settings, check `settings.daemon.enabled`
  - If enabled, try daemon first via `_try_daemon_embed_texts()`
  - If daemon returns result, use it
  - If daemon fails or disabled, fall back to direct embedding (existing code)
  - On fallback, print warning: `"Daemon unavailable, using in-process embedding (slower)"`
- [ ] Modify `embed_query()`:
  - Same pattern as `embed_texts()`

**Files to modify:**
- `src/vault_tools/lib/embeddings.py`

### Task 8: Add CLI Commands for Daemon

Add daemon management commands to CLI.

- [ ] Create `src/vault_tools/cli/daemon.py` with Click command group:
  - `vault-tools daemon start` - Explicitly start daemon (useful for pre-warming)
  - `vault-tools daemon stop` - Stop daemon (no confirmation needed)
  - `vault-tools daemon status` - Show detailed status:
    - Running/Stopped
    - PID
    - Code version hash
    - Uptime
    - Memory RSS (from `/proc/{pid}/status`)
    - Requests served
    - Model load time
  - `vault-tools daemon restart` - Stop + start
  - `vault-tools daemon status --json` - JSON output for scripting
- [ ] Register command group in `main.py` with `cli.add_command(daemon)`

**Files to create:**
- `src/vault_tools/cli/daemon.py`

**Files to modify:**
- `src/vault_tools/cli/main.py`

### Task 9: Update __init__.py Exports

Export new modules from lib package.

- [ ] Add exports for:
  - `version_hash`: `compute_code_hash`, `get_code_version`
  - `daemon`: `EmbeddingDaemon`, `daemonize`, `get_socket_path`, `get_pid_path`
  - `daemon_client`: `DaemonClient`, `ensure_daemon`, `embed_texts_via_daemon`, `embed_query_via_daemon`

**Files to modify:**
- `src/vault_tools/lib/__init__.py`

### Task 10: Write Tests

Create tests for the new daemon functionality.

- [ ] `tests/test_version_hash.py`:
  - Test `compute_code_hash()` returns 16-char hex string
  - Test `compute_code_hash()` is deterministic (same result on repeated calls)
  - Test `get_code_version()` uses cached value
- [ ] `tests/test_daemon.py`:
  - Test daemon start/stop lifecycle (with mock model)
  - Test PID file creation and cleanup
  - Test stale PID detection and cleanup
  - Test socket permissions are 0600
  - Test idle timeout triggers shutdown
  - Test sequential request queuing
- [ ] `tests/test_daemon_client.py`:
  - Test connection to running daemon
  - Test version mismatch triggers restart
  - Test fallback on connection error
  - Test startup wait timeout
  - Test `flock()` prevents concurrent startup
- [ ] Add `tests/conftest.py` fixtures:
  - `mock_embedding_model` - Returns fake 1024-dim embeddings
  - `daemon_settings` - Settings with short timeouts for testing
  - `temp_socket_path` - Unique socket path per test

**Files to create:**
- `tests/test_version_hash.py`
- `tests/test_daemon.py`
- `tests/test_daemon_client.py`

**Files to modify:**
- `tests/conftest.py`

## Implementation Details

### Version Hash Algorithm

```python
import hashlib
import importlib.util
from pathlib import Path

_cached_hash: str | None = None

def compute_code_hash() -> str:
    """Compute SHA256 hash of all vault_tools Python files.

    Works correctly for both editable installs (pip install -e .)
    and regular wheel/sdist installs.
    """
    global _cached_hash
    if _cached_hash is not None:
        return _cached_hash

    spec = importlib.util.find_spec("vault_tools")
    if spec is None:
        raise RuntimeError("vault_tools package not found")

    # Prefer submodule_search_locations (works for both editable and regular installs)
    # Fall back to spec.origin for edge cases
    if spec.submodule_search_locations:
        pkg_dir = Path(spec.submodule_search_locations[0])
    elif spec.origin:
        pkg_dir = Path(spec.origin).parent
    else:
        raise RuntimeError("Cannot determine vault_tools package location")

    # Collect all .py files, excluding __pycache__, sorted for determinism
    py_files = sorted(
        p for p in pkg_dir.rglob("*.py")
        if "__pycache__" not in p.parts
    )

    hasher = hashlib.sha256()
    for py_file in py_files:
        # Include relative path to detect file renames/moves
        rel_path = py_file.relative_to(pkg_dir)
        hasher.update(str(rel_path).encode())
        hasher.update(py_file.read_bytes())

    _cached_hash = hasher.hexdigest()[:16]
    return _cached_hash

def get_code_version() -> str:
    """Get cached code version hash."""
    return compute_code_hash()
```

### Socket Path Selection

```python
import os
from pathlib import Path

def get_socket_path(settings: Settings) -> Path:
    """Get Unix socket path for daemon."""
    if settings.daemon.socket_path:
        return Path(settings.daemon.socket_path)

    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        return Path(runtime_dir) / "vault-tools-embedding.sock"
    return Path(f"/tmp/vault-tools-embedding-{os.getuid()}.sock")

def get_pid_path(settings: Settings) -> Path:
    """Get PID file path."""
    cache_dir = Path.home() / ".cache" / "vault-tools"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "daemon.pid"

def get_log_path(settings: Settings) -> Path:
    """Get log file path."""
    if settings.daemon.log_path:
        return Path(settings.daemon.log_path)
    cache_dir = Path.home() / ".cache" / "vault-tools"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "daemon.log"
```

### MessagePack RPC Protocol

Request format:
```python
{
    "method": "embed_texts",
    "params": {
        "texts": ["hello", "world"],
        "batch_size": 32,
        "device": "auto"
    },
    "id": 1
}
```

Response format:
```python
{
    "result": {
        "dense": b"<numpy array bytes>",  # np.float32, shape (n, 1024)
        "dense_shape": [2, 1024],
        "sparse": [{"hello": 0.5}, {"world": 0.5}]
    },
    "id": 1
}
```

Error response:
```python
{
    "error": {
        "code": -32000,
        "message": "Embedding generation failed: ..."
    },
    "id": 1
}
```

### Wire Protocol

```
[4 bytes: message length (big-endian uint32)][msgpack payload]
```

This allows reading the exact message size before deserializing.

### Daemon Lifecycle with flock()

```python
import fcntl
import os

def acquire_startup_lock(pid_path: Path) -> int:
    """Acquire exclusive lock for daemon startup.

    Returns file descriptor (caller must keep it open while daemon runs).
    """
    fd = os.open(pid_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        os.close(fd)
        raise DaemonError("Another daemon instance is starting")

def check_stale_pid(pid_path: Path, socket_path: Path) -> None:
    """Remove stale PID and socket files if daemon is dead."""
    if not pid_path.exists():
        return

    try:
        pid = int(pid_path.read_text().strip())
        os.kill(pid, 0)  # Check if process exists
        # Process alive - daemon is running
    except (ProcessLookupError, ValueError):
        # Process dead or invalid PID - cleanup
        pid_path.unlink(missing_ok=True)
        socket_path.unlink(missing_ok=True)
```

### Daemon Status Output

```
Embedding Daemon Status
═══════════════════════════════════════
Status:          running
PID:             12345
Code Version:    a1b2c3d4e5f6g7h8
Uptime:          2h 15m 30s
Memory (RSS):    2.1 GB
Model Load Time: 18.3s
Requests Served: 47
Last Activity:   5m ago
Socket:          /run/user/1000/vault-tools-embedding.sock
```

## Success Criteria

### Automated Verification:
- [ ] `just check` passes (format, lint, typecheck, test-cov)
- [ ] `just test tests/test_version_hash.py` - version hash tests pass
- [ ] `just test tests/test_daemon.py` - daemon lifecycle tests pass
- [ ] `just test tests/test_daemon_client.py` - client tests pass
- [ ] All tests use mock model (no 2GB download in CI)

### Manual Verification:
- [ ] `vault-tools daemon start` starts daemon in background
- [ ] `vault-tools daemon status` shows detailed running status
- [ ] `vault-tools search "test"` auto-starts daemon if not running
- [ ] Second `vault-tools search "test"` is noticeably faster (model pre-loaded)
- [ ] After modifying a `.py` file, next command restarts daemon with new version
- [ ] Daemon shuts down after 30 minutes of inactivity (test with short timeout)
- [ ] `vault-tools daemon stop` cleanly stops daemon
- [ ] With `daemon.enabled: false`, commands work without daemon (in-process)
- [ ] Socket file has permissions 0600

## Risks (Pre-Mortem)

### Tigers (Addressed):

1. **importlib.util.find_spec() editable install behavior** (HIGH)
   - Risk: `spec.origin` behaves differently in editable vs wheel installs
   - Mitigation: Use `spec.submodule_search_locations[0]` as primary, fall back to `Path(spec.origin).parent`
   - Updated implementation:
     ```python
     spec = importlib.util.find_spec("vault_tools")
     if spec.submodule_search_locations:
         pkg_dir = Path(spec.submodule_search_locations[0])
     elif spec.origin:
         pkg_dir = Path(spec.origin).parent
     else:
         raise RuntimeError("Cannot locate vault_tools package")
     ```
   - Added to: Task 2 (version_hash.py), Task 10 (explicit test for editable install)

2. **Daemon startup race condition** (HIGH)
   - Risk: Two CLI invocations racing to start daemon, LOCK_NB throws rather than waits
   - Mitigation: Two-phase startup pattern:
     1. Fast path: Check if daemon is ready (socket ping)
     2. Try `flock(LOCK_NB)` - winner starts daemon, losers get `BlockingIOError`
     3. Losers poll daemon health with timeout
   - Note: flock() releases automatically when process dies (kernel closes FDs)
   - Updated implementation in ensure_daemon():
     ```python
     def ensure_daemon(settings: Settings) -> bool:
         # Fast path: daemon already running
         if _daemon_ready(settings):
             return True

         lock_path = get_pid_path(settings).with_suffix('.lock')
         fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
         try:
             fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
         except BlockingIOError:
             os.close(fd)
             return _wait_for_daemon_ready(settings)  # Another process starting it

         try:
             if not _daemon_ready(settings):  # Double-check after lock
                 _start_daemon_process(settings)
                 return _wait_for_daemon_ready(settings)
             return True
         finally:
             os.close(fd)  # Release lock
     ```
   - Added to: Task 6 (daemon_client.py)

3. **MessagePack numpy serialization** (HIGH)
   - Risk: msgpack doesn't natively handle numpy arrays
   - Mitigation: Custom lightweight serialization (no external deps):
     ```python
     def pack_embeddings(embeddings: np.ndarray) -> dict:
         return {
             b"dtype": embeddings.dtype.str,  # Includes endianness (e.g., '<f4')
             b"shape": embeddings.shape,
             b"data": embeddings.tobytes(),
         }

     def unpack_embeddings(data: dict) -> np.ndarray:
         return np.frombuffer(
             data[b"data"],
             dtype=np.dtype(data[b"dtype"]),
         ).reshape(data[b"shape"]).copy()  # .copy() makes writable
     ```
   - Note: Use `strict_map_key=False` in unpackb() for bytes keys
   - Added to: Task 5 (daemon.py), Task 6 (daemon_client.py)

4. **IndexError shadows built-in** (MEDIUM)
   - Risk: `exceptions.py:58` defines `class IndexError(VaultToolsError)` which shadows Python's built-in
   - Mitigation: Rename to `IndexingError` to avoid accidental catch of wrong exception type
   - Added to: Task 4 (exceptions.py) - rename existing class before adding DaemonError

5. **Socket permission check on stale socket** (MEDIUM)
   - Risk: Attacker could pre-create socket with wrong permissions
   - Mitigation: Always unlink existing socket before bind(), verify PID file ownership
   - Updated implementation:
     ```python
     def _bind_socket(socket_path: Path) -> socket.socket:
         # Always remove existing socket (handles attacker-created files)
         socket_path.unlink(missing_ok=True)

         sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
         sock.bind(str(socket_path))
         os.chmod(socket_path, 0o600)  # Ensure correct permissions
         return sock
     ```
   - Added to: Task 5 (daemon.py)

6. **No health check during long operations** (MEDIUM)
   - Risk: 5+ minute batch could look like hung daemon to client
   - Mitigation: Add progress protocol for long batches (>100 texts):
     - Server sends periodic `{"progress": {"current": N, "total": M}}` messages
     - Client can display progress or detect stall (no progress in 60s)
   - Note: For v1, document that request_timeout (5 min default) should be set appropriately
   - Added to: Out of Scope for v1 (document timeout configuration)

### Tigers (Previously Identified):
- **flock() not supported on all filesystems (NFS, some network mounts)** (MEDIUM)
  - Mitigation: Document requirement for local filesystem. Fall back to in-process if flock fails.
- **MessagePack version incompatibility** (LOW)
  - Mitigation: Pin msgpack version, use simple types only (no ext types)
- **Daemon crashes leave orphaned socket file** (MEDIUM)
  - Mitigation: Stale PID detection removes socket. Also unlink socket before bind.

### Elephants:
- **First invocation still slow (model load)** (EXPECTED)
  - Note: This is unavoidable. User can pre-warm with `daemon start` if desired.
- **Memory usage: daemon keeps 2GB model in RAM** (EXPECTED)
  - Note: Trade-off for speed. 30-minute timeout releases memory eventually.
- **Daemon log rotation not addressed** (LOW)
  - Note: Log file at `~/.cache/vault-tools/daemon.log` will grow unbounded.
  - Mitigation for v2: Implement simple rotation (rename when >10MB) or document logrotate setup.

## Out of Scope

- Systemd service unit file (user can create if desired)
- Multi-model support (only BGE-M3 for now)
- Remote daemon (network socket) - local Unix socket only
- Daemon clustering/load balancing
- Automatic daemon startup on system boot
- CLI `--no-daemon` flag (use config `daemon.enabled: false`)
- Hot-reload of configuration (restart daemon instead)
- Progress protocol for long batches (v2 feature)

---

## Pre-Mortem Log

### 2026-01-18 - Deep Pre-Mortem

- **Mode:** deep
- **Tigers identified:** 6 (3 HIGH, 3 MEDIUM)
- **Elephants:** 3
- **Paper tigers:** 4
- **Action:** Researched mitigations, updated plan

**HIGH severity mitigations added:**
1. importlib.util.find_spec() → Use submodule_search_locations
2. Daemon startup race → Two-phase flock pattern
3. MessagePack numpy → Custom tobytes/frombuffer serialization

**MEDIUM severity mitigations added:**
4. IndexError shadow → Rename to IndexingError
5. Socket permissions → Always unlink before bind
6. Long operation health → Document timeout config (v1), progress protocol (v2)
