"""Tests for parsing AU entries out of titledb.xml."""

import pathlib

import pytest

from lockss_common import parse_titledb

FIXTURES = pathlib.Path(__file__).parent / 'fixtures'


@pytest.fixture
def entries():
    return parse_titledb((FIXTURES / 'titledb.xml').read_text(encoding='utf-8'))


def test_finds_every_au_that_declares_a_plugin(entries):
    assert len(entries) == 5


def test_skips_titleset_definitions_that_have_no_plugin(entries):
    assert all(entry.plugin for entry in entries)
    assert not any('All ' in entry.name for entry in entries)


def test_carries_pub_down_through_without_filtering(entries):
    states = sorted(str(entry.pub_down) for entry in entries)
    assert states == ['None', 'false', 'false', 'true', 'true']


def test_is_open_is_true_only_for_pub_down_false(entries):
    open_names = {entry.name for entry in entries if entry.is_open}
    assert open_names == {'UM_c13215_s2127106', 'UM_c18703_s2759399'}


def test_an_au_missing_pub_down_is_not_treated_as_open(entries):
    no_pub_down = next(e for e in entries if e.name == 'NoPubDown-Collection')
    assert no_pub_down.pub_down is None
    assert no_pub_down.is_open is False


def test_pub_down_is_excluded_from_the_auid_parameters(entries):
    """pub_down is a status marker, not a definitional parameter."""
    assert all('pub_down' not in entry.params for entry in entries)


def test_captures_the_publisher_attribute(entries):
    publishers = {entry.publisher for entry in entries}
    assert 'Traverse Area District Library' in publishers
    assert '' not in publishers


def test_entry_exposes_its_auid(entries):
    entry = next(e for e in entries if e.name == 'TADL-Friends-Minutes')
    assert entry.auid == (
        'edu|auburn|adpn|directory|AuburnDirectoryPlugin'
        '&base_url~https%3A%2F%2Fstaging%2Emipres%2Eorg%2Fstaged%2F'
        '&directory~TADL-Friends-Minutes'
    )


def test_skips_an_entry_that_has_parameters_but_no_plugin():
    """Without a plugin ID there is no AUID to generate, so the entry is unusable."""
    xml = """<lockss-config>
      <property name="org.lockss.title">
        <property name="Plugin-Less">
          <property name="param.1">
            <property name="key" value="base_url"/>
            <property name="value" value="https://example.org/"/>
          </property>
        </property>
      </property>
    </lockss-config>"""
    assert parse_titledb(xml) == []


def test_skips_an_entry_that_has_a_plugin_but_no_parameters():
    xml = """<lockss-config>
      <property name="org.lockss.title">
        <property name="Param-Less">
          <property name="plugin" value="edu.auburn.adpn.directory.AuburnDirectoryPlugin"/>
        </property>
      </property>
    </lockss-config>"""
    assert parse_titledb(xml) == []
