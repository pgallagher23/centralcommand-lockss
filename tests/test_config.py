"""Tests for configuration, credential, and node-URL handling."""

import pytest

import lockss_common
from lockss_common import (
    DEFAULT_API_PORT,
    LockssNode,
    api_base_url,
    load_credentials,
)


def test_api_base_url_uses_the_rest_port_not_the_lcap_port():
    """The peer list advertises LCAP (9729); the REST API lives elsewhere."""
    node = LockssNode(ip='141.218.39.2', lcap_port=9729, label='wmu')
    assert api_base_url(node) == f'http://141.218.39.2:{DEFAULT_API_PORT}'


def test_api_base_url_default_port_is_24620():
    assert DEFAULT_API_PORT == 24620


def test_api_base_url_honors_an_overridden_scheme_and_port():
    node = LockssNode(ip='10.0.0.1', lcap_port=9729)
    assert api_base_url(node, scheme='https', port=8443) == 'https://10.0.0.1:8443'


def test_load_credentials_reads_the_environment(monkeypatch):
    monkeypatch.setenv('LOCKSS_USERNAME', 'lockss')
    monkeypatch.setenv('LOCKSS_PASSWORD', 's3cret')
    assert load_credentials() == ('lockss', 's3cret')


def test_load_credentials_falls_back_to_a_dotenv_file(monkeypatch, tmp_path):
    monkeypatch.delenv('LOCKSS_USERNAME', raising=False)
    monkeypatch.delenv('LOCKSS_PASSWORD', raising=False)
    (tmp_path / '.env').write_text(
        'LOCKSS_USERNAME=fromfile\nLOCKSS_PASSWORD=filepass\n', encoding='utf-8'
    )
    assert load_credentials(env_file=tmp_path / '.env') == ('fromfile', 'filepass')


def test_real_environment_wins_over_the_dotenv_file(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCKSS_USERNAME', 'fromenv')
    monkeypatch.setenv('LOCKSS_PASSWORD', 'envpass')
    (tmp_path / '.env').write_text(
        'LOCKSS_USERNAME=fromfile\nLOCKSS_PASSWORD=filepass\n', encoding='utf-8'
    )
    assert load_credentials(env_file=tmp_path / '.env') == ('fromenv', 'envpass')


def test_load_credentials_raises_a_named_error_when_unset(monkeypatch, tmp_path):
    monkeypatch.delenv('LOCKSS_USERNAME', raising=False)
    monkeypatch.delenv('LOCKSS_PASSWORD', raising=False)
    with pytest.raises(lockss_common.ConfigError, match='LOCKSS_PASSWORD'):
        load_credentials(env_file=tmp_path / 'absent.env')
