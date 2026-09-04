"""Tests for discovering LOCKSS nodes from the network's props file."""

import pathlib

import pytest
import requests

import lockss_common
from lockss_common import (
    DiscoveryError,
    LockssSettings,
    discover_nodes,
    load_lockss_settings,
)

FIXTURES = pathlib.Path(__file__).parent / 'fixtures'
TITLEDB = 'https://staging.example.org/titledb.xml'


class FakeResponse:
    def __init__(self, text: str, status: int = 200):
        self.text = text
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'{self.status_code} error')


@pytest.fixture
def settings(tmp_path):
    return LockssSettings(
        xml_url='https://props.example.org/lockss.xml',
        api_scheme='http',
        api_port=24620,
    )


def test_discover_nodes_returns_the_networks_nodes(monkeypatch, settings):
    xml = (FIXTURES / 'lockss.xml').read_text(encoding='utf-8')
    monkeypatch.setattr(requests, 'get', lambda url, timeout: FakeResponse(xml))

    nodes = discover_nodes(settings)

    assert len(nodes) == 6
    assert nodes[0].label == 'lockss.library.wmich.edu'


def test_discover_nodes_fails_loudly_when_props_is_unreachable(monkeypatch, settings):
    """No cache, no fallback list: an unreachable props file stops the run."""
    def boom(url, timeout):
        raise requests.ConnectionError('name resolution failed')

    monkeypatch.setattr(requests, 'get', boom)

    with pytest.raises(DiscoveryError, match='props.example.org'):
        discover_nodes(settings)


def test_discover_nodes_fails_loudly_on_an_http_error(monkeypatch, settings):
    monkeypatch.setattr(requests, 'get', lambda url, timeout: FakeResponse('', 503))

    with pytest.raises(DiscoveryError, match='props.example.org'):
        discover_nodes(settings)


def test_discover_nodes_fails_loudly_when_the_peer_list_is_empty(monkeypatch, settings):
    xml = '<lockss-config><property name="id.initialV3PeerList"><list/></property></lockss-config>'
    monkeypatch.setattr(requests, 'get', lambda url, timeout: FakeResponse(xml))

    with pytest.raises(DiscoveryError, match='no nodes'):
        discover_nodes(settings)


def test_settings_default_to_the_mdpn_props_file_and_rest_port(monkeypatch, tmp_path):
    monkeypatch.setenv(lockss_common.TITLEDB_URL_VAR, TITLEDB)

    loaded = load_lockss_settings(env_file=tmp_path / 'absent.env')

    assert loaded.xml_url == lockss_common.DEFAULT_LOCKSS_XML_URL
    assert loaded.api_port == 24620
    assert loaded.api_scheme == 'http'


def test_settings_are_read_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv(lockss_common.XML_URL_VAR, 'https://props.example.org/lockss.xml')
    monkeypatch.setenv(lockss_common.API_SCHEME_VAR, 'https')
    monkeypatch.setenv(lockss_common.API_PORT_VAR, '8443')
    monkeypatch.setenv(lockss_common.TITLEDB_URL_VAR, TITLEDB)

    loaded = load_lockss_settings(env_file=tmp_path / 'absent.env')

    assert loaded.xml_url == 'https://props.example.org/lockss.xml'
    assert loaded.api_scheme == 'https'
    assert loaded.api_port == 8443


def test_settings_fall_back_to_the_dotenv_file(tmp_path):
    env_file = tmp_path / '.env'
    env_file.write_text(
        'LOCKSS_XML_URL=https://props.fromfile.org/lockss.xml\n'
        'LOCKSS_API_SCHEME=https\n'
        'LOCKSS_API_PORT=9443\n'
        f'LOCKSS_TITLEDB_URL={TITLEDB}\n',
        encoding='utf-8',
    )

    loaded = load_lockss_settings(env_file=env_file)

    assert loaded.xml_url == 'https://props.fromfile.org/lockss.xml'
    assert loaded.api_scheme == 'https'
    assert loaded.api_port == 9443


def test_real_environment_wins_over_the_dotenv_file(monkeypatch, tmp_path):
    """Same precedence rule the credentials already follow."""
    env_file = tmp_path / '.env'
    env_file.write_text(
        'LOCKSS_XML_URL=https://props.fromfile.org/lockss.xml\n'
        f'LOCKSS_TITLEDB_URL={TITLEDB}\n',
        encoding='utf-8',
    )
    monkeypatch.setenv(lockss_common.XML_URL_VAR, 'https://props.fromenv.org/lockss.xml')

    assert load_lockss_settings(env_file=env_file).xml_url == (
        'https://props.fromenv.org/lockss.xml'
    )


def test_settings_api_urls_pair_each_node_with_its_rest_endpoint(monkeypatch, settings):
    xml = (FIXTURES / 'lockss.xml').read_text(encoding='utf-8')
    monkeypatch.setattr(requests, 'get', lambda url, timeout: FakeResponse(xml))

    urls = [settings.api_url(node) for node in discover_nodes(settings)]

    assert urls[0] == 'http://141.218.39.2:24620'
    assert urls[-1] == 'http://171.66.236.11:24620'


def test_a_non_numeric_api_port_is_a_clear_configuration_error(monkeypatch, tmp_path):
    monkeypatch.setenv(lockss_common.API_PORT_VAR, 'not-a-port')
    monkeypatch.setenv(lockss_common.TITLEDB_URL_VAR, TITLEDB)

    with pytest.raises(lockss_common.ConfigError, match=lockss_common.API_PORT_VAR):
        load_lockss_settings(env_file=tmp_path / 'absent.env')
