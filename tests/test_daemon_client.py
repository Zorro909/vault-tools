"""Tests for daemon client module."""

import socket
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from vault_tools.lib.daemon_client import (
    DaemonClient,
)
from vault_tools.lib.exceptions import DaemonConnectionError


class TestDaemonClient:
    """Tests for DaemonClient class."""

    def test_init_default(self) -> None:
        """Should initialize with default socket path."""
        client = DaemonClient()
        assert client.socket_path is not None
        assert client.timeout == 300.0
        assert client._sock is None

    def test_init_custom(self, tmp_path: Path) -> None:
        """Should accept custom socket path and timeout."""
        socket_path = tmp_path / "test.sock"
        client = DaemonClient(socket_path=socket_path, timeout=60.0)
        assert client.socket_path == socket_path
        assert client.timeout == 60.0

    def test_connect_no_daemon(self, tmp_path: Path) -> None:
        """Should raise DaemonConnectionError when no daemon."""
        socket_path = tmp_path / "nonexistent.sock"
        client = DaemonClient(socket_path=socket_path)
        with pytest.raises(DaemonConnectionError):
            client.connect()

    def test_close_no_connection(self) -> None:
        """Should handle close when not connected."""
        client = DaemonClient()
        client.close()  # Should not raise

    def test_close_with_connection(self, tmp_path: Path) -> None:
        """Should close socket if connected."""
        client = DaemonClient()
        mock_sock = MagicMock(spec=socket.socket)
        client._sock = mock_sock
        client.close()
        mock_sock.close.assert_called_once()
        assert client._sock is None

    def test_call_connects_first(self, tmp_path: Path) -> None:
        """_call should connect if not already connected."""
        socket_path = tmp_path / "test.sock"
        client = DaemonClient(socket_path=socket_path)

        with pytest.raises(DaemonConnectionError):
            client._call("ping")


class TestDaemonClientIntegration:
    """Integration tests that require actual socket communication."""

    def test_ping_via_socketpair(self) -> None:
        """Test ping using socketpair for isolation."""
        from vault_tools.lib.daemon import _recv_message, _send_message

        server_sock, client_sock = socket.socketpair()
        try:
            client = DaemonClient()
            client._sock = client_sock

            # Simulate server response in background
            import threading

            def server_respond() -> None:
                request = _recv_message(server_sock, timeout=5.0)
                assert request["method"] == "ping"
                _send_message(
                    server_sock,
                    {"result": {"status": "ok", "version": "test123"}},
                )

            thread = threading.Thread(target=server_respond)
            thread.start()

            result = client.ping()
            thread.join(timeout=5.0)

            assert result["status"] == "ok"
            assert result["version"] == "test123"
        finally:
            server_sock.close()
            if client._sock:
                client.close()

    def test_embed_texts_via_socketpair(self) -> None:
        """Test embed_texts using socketpair."""
        from vault_tools.lib.daemon import _recv_message, _send_message

        server_sock, client_sock = socket.socketpair()
        try:
            client = DaemonClient()
            client._sock = client_sock

            # Simulate server response
            import threading

            def server_respond() -> None:
                request = _recv_message(server_sock, timeout=5.0)
                assert request["method"] == "embed_texts"
                assert request["params"]["texts"] == ["hello", "world"]

                # Return mock embeddings
                dense = np.zeros((2, 1024), dtype=np.float32)
                sparse = [{"hello": 1.0}, {"world": 1.0}]
                _send_message(
                    server_sock,
                    {"result": {"dense": dense, "sparse": sparse}},
                )

            thread = threading.Thread(target=server_respond)
            thread.start()

            result = client.embed_texts(["hello", "world"])
            thread.join(timeout=5.0)

            assert result.dense.shape == (2, 1024)
            assert len(result.sparse) == 2
        finally:
            server_sock.close()
            if client._sock:
                client.close()

    def test_embed_query_via_socketpair(self) -> None:
        """Test embed_query using socketpair."""
        from vault_tools.lib.daemon import _recv_message, _send_message

        server_sock, client_sock = socket.socketpair()
        try:
            client = DaemonClient()
            client._sock = client_sock

            # Simulate server response
            import threading

            def server_respond() -> None:
                request = _recv_message(server_sock, timeout=5.0)
                assert request["method"] == "embed_query"
                assert request["params"]["query"] == "test query"

                # Return mock embedding
                dense = np.zeros((1, 1024), dtype=np.float32)
                sparse = [{"test": 0.5, "query": 0.5}]
                _send_message(
                    server_sock,
                    {"result": {"dense": dense, "sparse": sparse}},
                )

            thread = threading.Thread(target=server_respond)
            thread.start()

            result = client.embed_query("test query")
            thread.join(timeout=5.0)

            assert result.dense.shape == (1, 1024)
            assert len(result.sparse) == 1
        finally:
            server_sock.close()
            if client._sock:
                client.close()
