"""
Shared test configuration.

The suite must never touch the network: these scripts talk to a live
preservation network, and a test that reaches out for real would be both slow
and capable of contacting production nodes. Socket creation is blocked so any
un-stubbed request fails loudly instead of silently succeeding.
"""

import socket

import pytest


class NetworkAccessDuringTest(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise NetworkAccessDuringTest(
            'A test tried to open a socket. Stub the request instead.'
        )

    monkeypatch.setattr(socket, 'socket', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)


@pytest.fixture(autouse=True)
def clean_lockss_env(monkeypatch):
    """
    Keep the developer's own LOCKSS_* exports out of the suite.

    Settings and credentials now come from the environment, so a shell with
    LOCKSS_API_PORT or a real password exported would otherwise leak into tests
    and make them pass or fail for reasons the test file does not show. Tests
    that need a value set it themselves.
    """
    for var in (
        'LOCKSS_USERNAME',
        'LOCKSS_PASSWORD',
        'LOCKSS_XML_URL',
        'LOCKSS_API_SCHEME',
        'LOCKSS_API_PORT',
        'LOCKSS_TITLEDB_URL',
    ):
        monkeypatch.delenv(var, raising=False)
