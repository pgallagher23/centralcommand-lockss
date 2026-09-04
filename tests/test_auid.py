"""
Tests for AUID generation.

Three scripts previously carried their own copy of this logic, two of them
divergent implementations. These tests pin the canonical behavior and prove the
hand-rolled variant agreed with it before it was deleted.
"""

import pathlib
import re
import urllib.parse

import pytest

from lockss_common import encode_auid_component, generate_auid, parse_titledb

FIXTURES = pathlib.Path(__file__).parent / 'fixtures'

AUBURN_PLUGIN = 'edu.auburn.adpn.directory.AuburnDirectoryPlugin'


def test_plugin_id_dots_become_pipes():
    auid = generate_auid(AUBURN_PLUGIN, {'directory': 'X'})
    assert auid.startswith('edu|auburn|adpn|directory|AuburnDirectoryPlugin&')


def test_periods_in_values_encode_as_uppercase_percent_2e():
    """LOCKSS requires literal periods encoded, and hex digits uppercased."""
    assert encode_auid_component('staging.mipres.org') == 'staging%2Emipres%2Eorg'


def test_reserved_characters_use_uppercase_hex():
    assert encode_auid_component('https://example.org/a b') == 'https%3A%2F%2Fexample%2Eorg%2Fa+b'


def test_empty_component_encodes_to_empty_string():
    assert encode_auid_component('') == ''


def test_full_auid_matches_the_lockss_format():
    auid = generate_auid(
        AUBURN_PLUGIN,
        {
            'base_url': 'https://staging.mipres.org/staged/',
            'directory': 'TADL-Friends-Minutes',
        },
    )
    assert auid == (
        'edu|auburn|adpn|directory|AuburnDirectoryPlugin'
        '&base_url~https%3A%2F%2Fstaging%2Emipres%2Eorg%2Fstaged%2F'
        '&directory~TADL-Friends-Minutes'
    )


def test_params_are_ordered_by_key_not_by_insertion():
    unsorted = generate_auid(AUBURN_PLUGIN, {'directory': 'D', 'base_url': 'http://x/'})
    assert unsorted.index('base_url~') < unsorted.index('directory~')


# ---------------------------------------------------------------------------
# Equivalence with the hand-rolled implementation that streamlit_app.py used.
# Reproduced verbatim here so its behavior stays pinned after deletion.
# ---------------------------------------------------------------------------

def _legacy_encode_component(s: str) -> str:
    if not s:
        return ""
    encoded = urllib.parse.quote_plus(s, safe='').replace('.', '%2E')
    return re.sub(r'%([0-9a-fA-F]{2})', lambda m: f'%{m.group(1).upper()}', encoded)


def _legacy_generate_auid(plugin: str, params: dict) -> str:
    encoded_plugin = plugin.replace('.', '|')
    param_parts = []
    for key in sorted(params.keys()):
        param_parts.append(f'{key}~{_legacy_encode_component(params[key])}')
    return f"{encoded_plugin}&{'&'.join(param_parts)}"


@pytest.fixture
def titledb_entries():
    xml = (FIXTURES / 'titledb.xml').read_text(encoding='utf-8')
    return parse_titledb(xml)


def test_canonical_auid_matches_the_legacy_implementation(titledb_entries):
    assert titledb_entries, 'fixture produced no AU entries'
    for entry in titledb_entries:
        assert generate_auid(entry.plugin, entry.params) == _legacy_generate_auid(
            entry.plugin, entry.params
        ), f'AUID divergence for {entry.name}'
