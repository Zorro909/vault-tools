"""Embedding daemon server for persistent model loading."""

from __future__ import annotations

import contextlib
import os
import signal
import socket
import struct
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import msgpack
import numpy as np

from vault_tools.lib.exceptions import DaemonError
from vault_tools.lib.logging import get_logger
from vault_tools.lib.version_hash import get_code_version

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)

# Wire protocol: 4-byte length prefix (big-endian) + msgpack payload
HEADER_SIZE = 4
MAX_MESSAGE_SIZE = 100 * 1024 * 1024  # 100MB max message

# Default paths
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "vault-tools"


def get_socket_path(custom_path: str | None = None) -> Path:
    """Get the Unix socket path for the daemon.

    Args:
        custom_path: Optional custom socket path

    Returns:
        Path to the socket file
    """
    if custom_path:
        return Path(os.path.expanduser(custom_path))
    return DEFAULT_CACHE_DIR / "daemon.sock"


def get_pid_path(socket_path: Path | None = None) -> Path:
    """Get the PID file path for the daemon.

    Args:
        socket_path: Socket path to derive PID path from

    Returns:
        Path to the PID file
    """
    if socket_path is None:
        socket_path = get_socket_path()
    return socket_path.with_suffix(".pid")


def get_log_path(custom_path: str | None = None) -> Path:
    """Get the log file path for the daemon.

    Args:
        custom_path: Optional custom log path

    Returns:
        Path to the log file
    """
    if custom_path:
        return Path(os.path.expanduser(custom_path))
    return DEFAULT_CACHE_DIR / "daemon.log"


def _serialize_numpy(arr: np.ndarray[Any, np.dtype[np.floating[Any]]]) -> bytes:
    """Serialize numpy array to bytes.

    Args:
        arr: Numpy array to serialize

    Returns:
        Serialized bytes with shape info prefix
    """
    # Format: shape_len (1 byte) + shape (4 bytes per dim, little-endian) + data
    # Use explicit packing to avoid alignment issues
    shape = arr.shape
    parts = [struct.pack("<B", len(shape))]  # 1 byte: number of dimensions
    for dim in shape:
        parts.append(struct.pack("<I", dim))  # 4 bytes each: dimension sizes
    parts.append(arr.astype(np.float32).tobytes())  # array data
    return b"".join(parts)


def _deserialize_numpy(data: bytes) -> np.ndarray[Any, np.dtype[np.float32]]:
    """Deserialize bytes to numpy array.

    Args:
        data: Serialized numpy data

    Returns:
        Numpy array
    """
    shape_len = data[0]
    shape_end = 1 + shape_len * 4
    shape = struct.unpack(f"<{shape_len}I", data[1:shape_end])
    arr_data = data[shape_end:]
    return np.frombuffer(arr_data, dtype=np.float32).reshape(shape).copy()


def _send_message(sock: socket.socket, data: dict[str, Any]) -> None:
    """Send a msgpack message with length prefix.

    Args:
        sock: Socket to send on
        data: Data to serialize and send
    """

    # Custom encoder for numpy arrays
    def encode_numpy(obj: Any) -> Any:
        if isinstance(obj, np.ndarray):
            return {"__numpy__": True, "data": _serialize_numpy(obj)}
        return obj

    packed = msgpack.packb(data, default=encode_numpy, use_bin_type=True)
    header = struct.pack(">I", len(packed))
    sock.sendall(header + packed)


def _recv_message(sock: socket.socket, timeout: float | None = None) -> dict[str, Any]:
    """Receive a msgpack message with length prefix.

    Args:
        sock: Socket to receive from
        timeout: Optional timeout in seconds

    Returns:
        Deserialized message data

    Raises:
        DaemonError: If message cannot be received
    """
    if timeout:
        sock.settimeout(timeout)

    # Read header
    header = b""
    while len(header) < HEADER_SIZE:
        chunk = sock.recv(HEADER_SIZE - len(header))
        if not chunk:
            raise DaemonError("Connection closed while reading header")
        header += chunk

    msg_len = struct.unpack(">I", header)[0]
    if msg_len > MAX_MESSAGE_SIZE:
        raise DaemonError(f"Message too large: {msg_len} bytes")

    # Read body
    data = b""
    while len(data) < msg_len:
        chunk = sock.recv(min(65536, msg_len - len(data)))
        if not chunk:
            raise DaemonError("Connection closed while reading body")
        data += chunk

    # Custom decoder for numpy arrays
    def decode_numpy(obj: Any) -> Any:
        if isinstance(obj, dict) and obj.get("__numpy__"):
            return _deserialize_numpy(obj["data"])
        return obj

    result: dict[str, Any] = msgpack.unpackb(data, raw=False, object_hook=decode_numpy)
    return result


class EmbeddingDaemon:
    """Unix socket server for embedding requests."""

    def __init__(
        self,
        socket_path: Path,
        idle_timeout: int = 1800,
        request_timeout: int = 300,
        device: str = "auto",
    ) -> None:
        """Initialize the daemon.

        Args:
            socket_path: Path to Unix socket
            idle_timeout: Seconds of inactivity before shutdown
            request_timeout: Max seconds per request
            device: Device for embedding model
        """
        self.socket_path = socket_path
        self.idle_timeout = idle_timeout
        self.request_timeout = request_timeout
        self.device = device

        self._server_socket: socket.socket | None = None
        self._running = False
        self._last_request_time = time.time()
        self._request_count = 0
        self._start_time: float | None = None
        self._version = get_code_version()

    def _handle_request(self, request: dict[str, Any]) -> dict[str, Any]:
        """Handle a single RPC request.

        Args:
            request: Request with 'method' and optional 'params'

        Returns:
            Response dict with 'result' or 'error'
        """
        method = request.get("method")
        params = request.get("params", {})

        try:
            if method == "ping":
                return {"result": {"status": "ok", "version": self._version}}

            elif method == "get_status":
                return {
                    "result": {
                        "version": self._version,
                        "uptime": time.time() - (self._start_time or time.time()),
                        "request_count": self._request_count,
                        "idle_seconds": time.time() - self._last_request_time,
                        "pid": os.getpid(),
                    }
                }

            elif method == "embed_texts":
                # Lazy import to avoid loading model until needed
                from vault_tools.lib.embeddings import embed_texts

                texts = params.get("texts", [])
                batch_size = params.get("batch_size", 32)

                result = embed_texts(
                    texts,
                    batch_size=batch_size,
                    device=self.device,
                )

                return {
                    "result": {
                        "dense": result.dense,
                        "sparse": result.sparse,
                    }
                }

            elif method == "embed_query":
                from vault_tools.lib.embeddings import embed_query

                query = params.get("query", "")
                result = embed_query(query, device=self.device)

                return {
                    "result": {
                        "dense": result.dense,
                        "sparse": result.sparse,
                    }
                }

            elif method == "shutdown":
                self._running = False
                return {"result": {"status": "shutting_down"}}

            else:
                return {"error": f"Unknown method: {method}"}

        except Exception as e:
            logger.exception("request_handler_error", method=method)
            return {"error": str(e)}

    def _handle_client(self, client_socket: socket.socket) -> None:
        """Handle a client connection.

        Args:
            client_socket: Connected client socket
        """
        try:
            client_socket.settimeout(self.request_timeout)

            while self._running:
                try:
                    request = _recv_message(client_socket, timeout=self.request_timeout)
                except TimeoutError:
                    break
                except DaemonError:
                    break

                self._last_request_time = time.time()
                self._request_count += 1

                response = self._handle_request(request)
                _send_message(client_socket, response)

                # Single request per connection for simplicity
                break

        finally:
            client_socket.close()

    def _setup_signals(self) -> None:
        """Set up signal handlers for graceful shutdown."""

        def shutdown_handler(signum: int, frame: Any) -> None:
            logger.info("shutdown_signal_received", signal=signum)
            self._running = False

        signal.signal(signal.SIGTERM, shutdown_handler)
        signal.signal(signal.SIGINT, shutdown_handler)

    def run(self) -> None:
        """Run the daemon server loop."""
        self._setup_signals()
        self._running = True
        self._start_time = time.time()

        # Ensure directory exists
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)

        # Remove stale socket
        if self.socket_path.exists():
            self.socket_path.unlink()

        # Create server socket
        self._server_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_socket.bind(str(self.socket_path))
        self._server_socket.listen(5)

        # Set socket permissions (user-only)
        os.chmod(self.socket_path, 0o600)

        # Set timeout for idle checking
        self._server_socket.settimeout(10.0)

        logger.info(
            "daemon_started",
            socket=str(self.socket_path),
            version=self._version[:12],
            idle_timeout=self.idle_timeout,
        )

        try:
            while self._running:
                # Check idle timeout
                idle_time = time.time() - self._last_request_time
                if idle_time > self.idle_timeout:
                    logger.info("daemon_idle_shutdown", idle_seconds=idle_time)
                    break

                try:
                    client_socket, _ = self._server_socket.accept()
                    self._handle_client(client_socket)
                except TimeoutError:
                    # Check idle timeout on accept timeout
                    continue
                except OSError as e:
                    if self._running:
                        logger.error("accept_error", error=str(e))
                    break

        finally:
            self._cleanup()

    def _cleanup(self) -> None:
        """Clean up daemon resources."""
        if self._server_socket:
            self._server_socket.close()
            self._server_socket = None

        if self.socket_path.exists():
            with contextlib.suppress(OSError):
                self.socket_path.unlink()

        pid_path = get_pid_path(self.socket_path)
        if pid_path.exists():
            with contextlib.suppress(OSError):
                pid_path.unlink()

        logger.info("daemon_stopped")


def daemonize(
    socket_path: Path,
    pid_path: Path,
    log_path: Path,
    idle_timeout: int = 1800,
    request_timeout: int = 300,
    device: str = "auto",
) -> None:
    """Fork into background daemon process.

    Uses double-fork pattern to fully detach from terminal.

    Args:
        socket_path: Path for Unix socket
        pid_path: Path for PID file
        log_path: Path for log file
        idle_timeout: Idle timeout in seconds
        request_timeout: Request timeout in seconds
        device: Device for embedding model
    """
    # First fork
    pid = os.fork()
    if pid > 0:
        # Parent exits
        sys.exit(0)

    # Create new session
    os.setsid()

    # Second fork
    pid = os.fork()
    if pid > 0:
        sys.exit(0)

    # Redirect standard file descriptors
    sys.stdout.flush()
    sys.stderr.flush()

    # Ensure log directory exists
    log_path.parent.mkdir(parents=True, exist_ok=True)

    with open("/dev/null") as devnull:
        os.dup2(devnull.fileno(), sys.stdin.fileno())

    log_file = open(log_path, "a")  # noqa: SIM115
    os.dup2(log_file.fileno(), sys.stdout.fileno())
    os.dup2(log_file.fileno(), sys.stderr.fileno())

    # Write PID file
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text(str(os.getpid()))

    # Run daemon
    daemon = EmbeddingDaemon(
        socket_path=socket_path,
        idle_timeout=idle_timeout,
        request_timeout=request_timeout,
        device=device,
    )
    daemon.run()


def is_daemon_running(socket_path: Path | None = None) -> bool:
    """Check if a daemon is currently running.

    Args:
        socket_path: Optional socket path to check

    Returns:
        True if daemon appears to be running
    """
    if socket_path is None:
        socket_path = get_socket_path()

    pid_path = get_pid_path(socket_path)

    if not pid_path.exists():
        return False

    try:
        pid = int(pid_path.read_text().strip())
        # Check if process exists
        os.kill(pid, 0)
        return True
    except (ValueError, OSError, ProcessLookupError):
        # Stale PID file
        return False


def stop_daemon(socket_path: Path | None = None, timeout: float = 5.0) -> bool:
    """Stop a running daemon.

    Args:
        socket_path: Optional socket path
        timeout: Seconds to wait for graceful shutdown

    Returns:
        True if daemon was stopped
    """
    if socket_path is None:
        socket_path = get_socket_path()

    pid_path = get_pid_path(socket_path)

    if not pid_path.exists():
        return False

    try:
        pid = int(pid_path.read_text().strip())
    except (ValueError, OSError):
        return False

    # Try graceful shutdown via socket first
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(2.0)
        sock.connect(str(socket_path))
        _send_message(sock, {"method": "shutdown"})
        sock.close()

        # Wait for graceful shutdown
        start = time.time()
        while time.time() - start < timeout:
            try:
                os.kill(pid, 0)
                time.sleep(0.1)
            except OSError:
                return True

    except (OSError, DaemonError):
        pass

    # Force kill if still running
    try:
        os.kill(pid, signal.SIGTERM)
        time.sleep(0.5)
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass

    # Clean up files
    for path in [socket_path, pid_path]:
        if path.exists():
            with contextlib.suppress(OSError):
                path.unlink()

    return True


def get_daemon_status(socket_path: Path | None = None) -> dict[str, Any] | None:
    """Get status from a running daemon.

    Args:
        socket_path: Optional socket path

    Returns:
        Status dict or None if not running
    """
    if socket_path is None:
        socket_path = get_socket_path()

    if not is_daemon_running(socket_path):
        return None

    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5.0)
        sock.connect(str(socket_path))
        _send_message(sock, {"method": "get_status"})
        response = _recv_message(sock, timeout=5.0)
        sock.close()

        if "result" in response:
            result: dict[str, Any] = response["result"]
            return result
        return None

    except (OSError, DaemonError):
        return None
