"""Client for communicating with the embedding daemon."""

from __future__ import annotations

import contextlib
import fcntl
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vault_tools.lib.daemon import (
    _recv_message,
    _send_message,
    get_log_path,
    get_pid_path,
    get_socket_path,
    is_daemon_running,
)
from vault_tools.lib.exceptions import (
    DaemonConnectionError,
    DaemonError,
    DaemonVersionMismatchError,
)
from vault_tools.lib.logging import get_logger
from vault_tools.lib.version_hash import get_code_version

if TYPE_CHECKING:
    from vault_tools.lib.config import Settings
    from vault_tools.models.chunk import EmbeddingResult

logger = get_logger(__name__)


class DaemonClient:
    """Client for the embedding daemon."""

    def __init__(
        self,
        socket_path: Path | None = None,
        timeout: float = 300.0,
    ) -> None:
        """Initialize the client.

        Args:
            socket_path: Path to Unix socket (auto-detected if None)
            timeout: Request timeout in seconds
        """
        self.socket_path = socket_path or get_socket_path()
        self.timeout = timeout
        self._sock: socket.socket | None = None

    def connect(self) -> None:
        """Connect to the daemon.

        Raises:
            DaemonConnectionError: If connection fails
        """
        if self._sock is not None:
            return

        try:
            self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._sock.settimeout(self.timeout)
            self._sock.connect(str(self.socket_path))
        except OSError as e:
            self._sock = None
            raise DaemonConnectionError(f"Failed to connect to daemon: {e}") from e

    def close(self) -> None:
        """Close the connection."""
        if self._sock:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None

    def _call(self, method: str, **params: Any) -> Any:
        """Make an RPC call to the daemon.

        Args:
            method: Method name
            **params: Method parameters

        Returns:
            Result from daemon

        Raises:
            DaemonError: If call fails
        """
        if self._sock is None:
            self.connect()

        assert self._sock is not None

        try:
            _send_message(self._sock, {"method": method, "params": params})
            response = _recv_message(self._sock, timeout=self.timeout)

            if "error" in response:
                raise DaemonError(f"Daemon error: {response['error']}")

            return response.get("result")

        except (OSError, TimeoutError) as e:
            self.close()
            raise DaemonConnectionError(f"Communication error: {e}") from e

    def ping(self) -> dict[str, Any]:
        """Ping the daemon to check if it's alive.

        Returns:
            Status dict with version

        Raises:
            DaemonConnectionError: If ping fails
        """
        result: dict[str, Any] = self._call("ping")
        return result

    def get_status(self) -> dict[str, Any]:
        """Get daemon status.

        Returns:
            Detailed status dict
        """
        result: dict[str, Any] = self._call("get_status")
        return result

    def embed_texts(
        self,
        texts: list[str],
        batch_size: int = 32,
    ) -> EmbeddingResult:
        """Embed texts via daemon.

        Args:
            texts: Texts to embed
            batch_size: Batch size for processing

        Returns:
            EmbeddingResult with dense and sparse embeddings
        """
        from vault_tools.models.chunk import EmbeddingResult

        result = self._call("embed_texts", texts=texts, batch_size=batch_size)
        return EmbeddingResult(
            dense=result["dense"],
            sparse=result["sparse"],
        )

    def embed_query(self, query: str) -> EmbeddingResult:
        """Embed a query via daemon.

        Args:
            query: Query text

        Returns:
            EmbeddingResult
        """
        from vault_tools.models.chunk import EmbeddingResult

        result = self._call("embed_query", query=query)
        return EmbeddingResult(
            dense=result["dense"],
            sparse=result["sparse"],
        )

    def shutdown(self) -> None:
        """Request daemon shutdown."""
        with contextlib.suppress(DaemonError):
            self._call("shutdown")
        self.close()


def _start_daemon_process(settings: Settings) -> None:
    """Start a new daemon process.

    Args:
        settings: Application settings
    """
    socket_path = get_socket_path(settings.daemon.socket_path)
    pid_path = get_pid_path(socket_path)
    log_path = get_log_path(settings.daemon.log_path)

    # Ensure directories exist
    socket_path.parent.mkdir(parents=True, exist_ok=True)

    # Start daemon via subprocess to avoid import issues
    cmd = [
        sys.executable,
        "-c",
        f"""
import sys
sys.path.insert(0, '{Path(__file__).parent.parent.parent}')
from vault_tools.lib.daemon import daemonize
from pathlib import Path
daemonize(
    socket_path=Path('{socket_path}'),
    pid_path=Path('{pid_path}'),
    log_path=Path('{log_path}'),
    idle_timeout={settings.daemon.idle_timeout},
    request_timeout={settings.daemon.request_timeout},
    device='{settings.embedding.device}',
)
""",
    ]

    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def ensure_daemon(settings: Settings) -> DaemonClient | None:
    """Ensure daemon is running and return client.

    Uses flock for synchronization to prevent race conditions.

    Args:
        settings: Application settings

    Returns:
        Connected DaemonClient or None if daemon disabled/unavailable
    """
    if not settings.daemon.enabled:
        return None

    socket_path = get_socket_path(settings.daemon.socket_path)
    pid_path = get_pid_path(socket_path)

    # Use PID file for flock synchronization
    pid_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        # Try non-blocking lock first
        lock_fd = os.open(str(pid_path) + ".lock", os.O_CREAT | os.O_RDWR, 0o600)

        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            got_lock = True
        except OSError:
            # Another process is starting the daemon
            got_lock = False

        if got_lock:
            try:
                # Check if daemon is already running
                if is_daemon_running(socket_path):
                    client = DaemonClient(socket_path, timeout=settings.daemon.request_timeout)
                    try:
                        status = client.ping()
                        daemon_version = status.get("version", "")
                        code_version = get_code_version()

                        if daemon_version != code_version:
                            logger.info(
                                "daemon_version_mismatch",
                                daemon_version=daemon_version[:12],
                                code_version=code_version[:12],
                            )
                            # Stop old daemon and start new one
                            client.shutdown()
                            client.close()
                            time.sleep(0.5)
                        else:
                            # Ping consumed one connection, create fresh client
                            client.close()
                            return DaemonClient(
                                socket_path, timeout=settings.daemon.request_timeout
                            )

                    except DaemonConnectionError:
                        client.close()

                # Start daemon
                logger.info("starting_daemon", socket=str(socket_path))
                _start_daemon_process(settings)

            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)

        # Wait for daemon to be ready
        start_time = time.time()
        timeout = settings.daemon.startup_timeout

        while time.time() - start_time < timeout:
            if is_daemon_running(socket_path):
                client = DaemonClient(socket_path, timeout=settings.daemon.request_timeout)
                try:
                    status = client.ping()
                    code_version = get_code_version()
                    daemon_version = status.get("version", "")

                    if daemon_version == code_version:
                        logger.debug("daemon_connected", version=daemon_version[:12])
                        # Ping consumed one connection, create fresh client
                        client.close()
                        return DaemonClient(socket_path, timeout=settings.daemon.request_timeout)
                    else:
                        raise DaemonVersionMismatchError(daemon_version, code_version)

                except DaemonConnectionError:
                    client.close()

            time.sleep(0.2)

        logger.warning("daemon_startup_timeout", timeout=timeout)
        return None

    except Exception as e:
        logger.warning("daemon_ensure_failed", error=str(e))
        return None


def embed_texts_via_daemon(
    settings: Settings,
    texts: list[str],
    batch_size: int = 32,
) -> EmbeddingResult | None:
    """Embed texts via daemon if available.

    Args:
        settings: Application settings
        texts: Texts to embed
        batch_size: Batch size

    Returns:
        EmbeddingResult or None if daemon unavailable
    """
    client = ensure_daemon(settings)
    if client is None:
        return None

    try:
        return client.embed_texts(texts, batch_size=batch_size)
    except DaemonError as e:
        logger.warning("daemon_embed_texts_failed", error=str(e))
        return None
    finally:
        client.close()


def embed_query_via_daemon(
    settings: Settings,
    query: str,
) -> EmbeddingResult | None:
    """Embed query via daemon if available.

    Args:
        settings: Application settings
        query: Query text

    Returns:
        EmbeddingResult or None if daemon unavailable
    """
    client = ensure_daemon(settings)
    if client is None:
        return None

    try:
        return client.embed_query(query)
    except DaemonError as e:
        logger.warning("daemon_embed_query_failed", error=str(e))
        return None
    finally:
        client.close()
