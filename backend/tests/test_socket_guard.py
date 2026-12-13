"""The default suite must be offline."""

import socket

import pytest

from tests.conftest import NetworkBlockedError


def test_internet_connections_are_blocked():
    with pytest.raises(NetworkBlockedError):
        socket.create_connection(("127.0.0.1", 9), timeout=1)


def test_connect_ex_is_blocked_too():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(NetworkBlockedError):
            sock.connect_ex(("203.0.113.1", 80))
    finally:
        sock.close()
