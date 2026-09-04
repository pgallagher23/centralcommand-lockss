"""Tests for picking a node to query."""

import pytest
import requests

from lockss_common import DiscoveryError, LockssNode, LockssSettings, first_reachable

SETTINGS = LockssSettings(xml_url='https://props.example.org/lockss.xml')
NODES = [
    LockssNode(ip='10.0.0.1', lcap_port=9729, label='alpha'),
    LockssNode(ip='10.0.0.2', lcap_port=9729, label='beta'),
    LockssNode(ip='10.0.0.3', lcap_port=9729, label='gamma'),
]


class FakeResponse:
    def __init__(self, status):
        self.status_code = status


def _responder(monkeypatch, behavior):
    def fake_get(url, auth=None, timeout=None):
        return behavior(url)

    monkeypatch.setattr(requests, 'get', fake_get)


def test_returns_the_first_node_that_answers(monkeypatch):
    _responder(monkeypatch, lambda url: FakeResponse(200))
    assert first_reachable(NODES, SETTINGS, auth=None).label == 'alpha'


def test_skips_nodes_that_refuse_the_connection(monkeypatch):
    def behavior(url):
        if '10.0.0.1' in url:
            raise requests.ConnectionError('refused')
        return FakeResponse(200)

    _responder(monkeypatch, behavior)
    assert first_reachable(NODES, SETTINGS, auth=None).label == 'beta'


def test_skips_nodes_returning_a_server_error(monkeypatch):
    def behavior(url):
        if '10.0.0.1' in url or '10.0.0.2' in url:
            return FakeResponse(503)
        return FakeResponse(200)

    _responder(monkeypatch, behavior)
    assert first_reachable(NODES, SETTINGS, auth=None).label == 'gamma'


def test_a_401_still_counts_as_reachable(monkeypatch):
    """Bad credentials are a credentials problem, not an unreachable node."""
    _responder(monkeypatch, lambda url: FakeResponse(401))
    assert first_reachable(NODES, SETTINGS, auth=None).label == 'alpha'


def test_raises_when_no_node_answers(monkeypatch):
    def behavior(url):
        raise requests.ConnectionError('refused')

    _responder(monkeypatch, behavior)
    with pytest.raises(DiscoveryError, match='No LOCKSS node'):
        first_reachable(NODES, SETTINGS, auth=None)
