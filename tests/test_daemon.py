"""Tests for daemon module."""

import os
import socket
from pathlib import Path

import numpy as np
import pytest

from vault_tools.lib.daemon import (
    DEFAULT_CACHE_DIR,
    EmbeddingDaemon,
    _deserialize_numpy,
    _recv_message,
    _send_message,
    _serialize_numpy,
    get_log_path,
    get_pid_path,
    get_socket_path,
    is_daemon_running,
    stop_daemon,
)


class TestPathHelpers:
    """Tests for path helper functions."""

    def test_get_socket_path_default(self) -> None:
        """Default socket path should be in cache directory."""
        path = get_socket_path()
        assert path == DEFAULT_CACHE_DIR / "daemon.sock"

    def test_get_socket_path_custom(self) -> None:
        """Custom socket path should be expanded."""
        path = get_socket_path("~/custom/daemon.sock")
        assert path == Path.home() / "custom" / "daemon.sock"

    def test_get_pid_path(self) -> None:
        """PID path should be derived from socket path."""
        socket_path = Path("/tmp/test.sock")
        pid_path = get_pid_path(socket_path)
        assert pid_path == Path("/tmp/test.pid")

    def test_get_log_path_default(self) -> None:
        """Default log path should be in cache directory."""
        path = get_log_path()
        assert path == DEFAULT_CACHE_DIR / "daemon.log"

    def test_get_log_path_custom(self) -> None:
        """Custom log path should be expanded."""
        path = get_log_path("~/logs/daemon.log")
        assert path == Path.home() / "logs" / "daemon.log"


class TestNumpySerialization:
    """Tests for numpy serialization functions."""

    def test_serialize_deserialize_1d(self) -> None:
        """1D array should round-trip correctly."""
        arr = np.array([1.0, 2.0, 3.0], dtype=np.float32)
        serialized = _serialize_numpy(arr)
        result = _deserialize_numpy(serialized)
        np.testing.assert_array_equal(result, arr)

    def test_serialize_deserialize_2d(self) -> None:
        """2D array should round-trip correctly."""
        arr = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
        serialized = _serialize_numpy(arr)
        result = _deserialize_numpy(serialized)
        np.testing.assert_array_equal(result, arr)

    def test_serialize_preserves_shape(self) -> None:
        """Shape information should be preserved."""
        arr = np.zeros((5, 1024), dtype=np.float32)
        serialized = _serialize_numpy(arr)
        result = _deserialize_numpy(serialized)
        assert result.shape == arr.shape

    def test_dtype_is_float32(self) -> None:
        """Result should always be float32."""
        arr = np.array([1.0, 2.0], dtype=np.float64)
        serialized = _serialize_numpy(arr)
        result = _deserialize_numpy(serialized)
        assert result.dtype == np.float32


class TestMessageProtocol:
    """Tests for message send/receive functions."""

    def test_send_receive_simple(self) -> None:
        """Simple dict should round-trip through sockets."""
        server_sock, client_sock = socket.socketpair()
        try:
            data = {"method": "ping", "params": {}}
            _send_message(client_sock, data)
            received = _recv_message(server_sock, timeout=5.0)
            assert received == data
        finally:
            server_sock.close()
            client_sock.close()

    def test_send_receive_with_numpy(self) -> None:
        """Dict with numpy array should round-trip."""
        server_sock, client_sock = socket.socketpair()
        try:
            arr = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
            data = {"result": {"dense": arr}}
            _send_message(client_sock, data)
            received = _recv_message(server_sock, timeout=5.0)
            np.testing.assert_array_equal(received["result"]["dense"], arr)
        finally:
            server_sock.close()
            client_sock.close()

    def test_recv_timeout(self) -> None:
        """Should timeout when no data received."""
        server_sock, client_sock = socket.socketpair()
        try:
            with pytest.raises((TimeoutError, socket.timeout)):
                _recv_message(server_sock, timeout=0.1)
        finally:
            server_sock.close()
            client_sock.close()


class TestIsDaemonRunning:
    """Tests for is_daemon_running function."""

    def test_no_pid_file(self, tmp_path: Path) -> None:
        """Should return False when no PID file exists."""
        socket_path = tmp_path / "test.sock"
        assert is_daemon_running(socket_path) is False

    def test_stale_pid_file(self, tmp_path: Path) -> None:
        """Should return False for stale PID file."""
        socket_path = tmp_path / "test.sock"
        pid_path = tmp_path / "test.pid"
        pid_path.write_text("999999999")  # Non-existent PID
        assert is_daemon_running(socket_path) is False

    def test_current_process_pid(self, tmp_path: Path) -> None:
        """Should return True for current process PID."""
        socket_path = tmp_path / "test.sock"
        pid_path = tmp_path / "test.pid"
        pid_path.write_text(str(os.getpid()))
        assert is_daemon_running(socket_path) is True


class TestStopDaemon:
    """Tests for stop_daemon function."""

    def test_no_pid_file(self, tmp_path: Path) -> None:
        """Should return False when no daemon to stop."""
        socket_path = tmp_path / "test.sock"
        assert stop_daemon(socket_path) is False


class TestEmbeddingDaemon:
    """Tests for EmbeddingDaemon class."""

    def test_init(self, tmp_path: Path) -> None:
        """Should initialize with correct attributes."""
        socket_path = tmp_path / "test.sock"
        daemon = EmbeddingDaemon(
            socket_path=socket_path,
            idle_timeout=600,
            request_timeout=60,
            device="cpu",
        )
        assert daemon.socket_path == socket_path
        assert daemon.idle_timeout == 600
        assert daemon.request_timeout == 60
        assert daemon.device == "cpu"

    def test_handle_ping_request(self, tmp_path: Path) -> None:
        """Should handle ping request correctly."""
        socket_path = tmp_path / "test.sock"
        daemon = EmbeddingDaemon(socket_path=socket_path)

        response = daemon._handle_request({"method": "ping"})
        assert "result" in response
        assert response["result"]["status"] == "ok"
        assert "version" in response["result"]

    def test_handle_get_status_request(self, tmp_path: Path) -> None:
        """Should handle get_status request."""
        socket_path = tmp_path / "test.sock"
        daemon = EmbeddingDaemon(socket_path=socket_path)
        daemon._start_time = 100.0
        daemon._request_count = 5

        response = daemon._handle_request({"method": "get_status"})
        assert "result" in response
        result = response["result"]
        assert "version" in result
        assert result["request_count"] == 5
        assert "uptime" in result

    def test_handle_unknown_method(self, tmp_path: Path) -> None:
        """Should return error for unknown method."""
        socket_path = tmp_path / "test.sock"
        daemon = EmbeddingDaemon(socket_path=socket_path)

        response = daemon._handle_request({"method": "unknown"})
        assert "error" in response
        assert "unknown" in response["error"].lower()

    def test_handle_shutdown_request(self, tmp_path: Path) -> None:
        """Should set running to False on shutdown."""
        socket_path = tmp_path / "test.sock"
        daemon = EmbeddingDaemon(socket_path=socket_path)
        daemon._running = True

        response = daemon._handle_request({"method": "shutdown"})
        assert "result" in response
        assert response["result"]["status"] == "shutting_down"
        assert daemon._running is False
