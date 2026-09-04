"""Tests for locating and fetching titledb.xml."""

import pytest
import requests

import lockss_common
from lockss_common import ConfigError, fetch_titledb, load_lockss_settings

TITLEDB = 'https://staging.example.org/titledb.xml'


class FakeResponse:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'{self.status_code} error')


def test_titledb_url_comes_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv(lockss_common.TITLEDB_URL_VAR, TITLEDB)

    assert load_lockss_settings(env_file=tmp_path / 'absent.env').titledb_url == TITLEDB


def test_titledb_url_falls_back_to_the_dotenv_file(tmp_path):
    env_file = tmp_path / '.env'
    env_file.write_text(f'LOCKSS_TITLEDB_URL={TITLEDB}\n', encoding='utf-8')

    assert load_lockss_settings(env_file=env_file).titledb_url == TITLEDB


def test_real_environment_wins_over_the_dotenv_file(monkeypatch, tmp_path):
    env_file = tmp_path / '.env'
    env_file.write_text('LOCKSS_TITLEDB_URL=https://fromfile.example.org/t.xml\n', encoding='utf-8')
    monkeypatch.setenv(lockss_common.TITLEDB_URL_VAR, TITLEDB)

    assert load_lockss_settings(env_file=env_file).titledb_url == TITLEDB


def test_a_missing_titledb_url_is_a_clear_configuration_error(tmp_path):
    """
    Deliberately has no default: this value decides which catalog gets pushed
    to a live preservation network, so it must be stated, never guessed.
    """
    with pytest.raises(ConfigError, match=lockss_common.TITLEDB_URL_VAR):
        load_lockss_settings(env_file=tmp_path / 'absent.env')


def test_fetch_reads_a_local_file(tmp_path):
    local = tmp_path / 'titledb.xml'
    local.write_text('<lockss-config/>', encoding='utf-8')
    assert fetch_titledb(str(local)) == '<lockss-config/>'


def test_fetch_retrieves_an_http_url(monkeypatch):
    monkeypatch.setattr(
        requests, 'get', lambda url, timeout: FakeResponse('<lockss-config/>')
    )
    assert fetch_titledb('https://staging.example.org/titledb.xml') == '<lockss-config/>'


def test_fetch_raises_a_clear_error_when_the_url_is_unreachable(monkeypatch):
    def boom(url, timeout):
        raise requests.ConnectionError('refused')

    monkeypatch.setattr(requests, 'get', boom)
    with pytest.raises(ConfigError, match='staging.example.org'):
        fetch_titledb('https://staging.example.org/titledb.xml')


def test_fetch_raises_a_clear_error_when_the_local_file_is_missing(tmp_path):
    with pytest.raises(ConfigError, match='absent.xml'):
        fetch_titledb(str(tmp_path / 'absent.xml'))
