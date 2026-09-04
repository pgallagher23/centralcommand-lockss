"""
Tests for the Streamlit selection UI.

Streamlit ignores a widget's ``value`` argument once state exists under its
``key``, so a button that only updates a parallel set of selections has no
effect on the checkboxes themselves. These tests drive the real app through
AppTest to keep that regression out.
"""

import pathlib

import pytest

import lockss_common
from lockss_common import AuEntry, LockssNode, LockssSettings

APP = str(pathlib.Path(__file__).resolve().parent.parent / 'streamlit_app.py')

SETTINGS = LockssSettings(titledb_url='https://staging.example.org/titledb.xml')

NODES = [
    LockssNode(ip='10.0.0.1', lcap_port=9729, label='alpha'),
    LockssNode(ip='10.0.0.2', lcap_port=9729, label='beta'),
    LockssNode(ip='10.0.0.3', lcap_port=9729, label='gamma'),
]

AUS = [
    AuEntry(
        name='Open_One',
        plugin='edu.auburn.adpn.directory.AuburnDirectoryPlugin',
        params={'base_url': 'https://example.org/', 'directory': 'Open_One'},
        publisher='WMU',
        pub_down='false',
    ),
    AuEntry(
        name='Down_One',
        plugin='edu.auburn.adpn.directory.AuburnDirectoryPlugin',
        params={'base_url': 'https://example.org/', 'directory': 'Down_One'},
        publisher='TADL',
        pub_down='true',
    ),
]


@pytest.fixture
def app(monkeypatch):
    """The app with its data sources stubbed, run once and ready to interact."""
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(lockss_common, 'discover_nodes', lambda settings=None: NODES)
    monkeypatch.setattr(lockss_common, 'load_credentials', lambda *a, **k: ('u', 'p'))
    monkeypatch.setattr(lockss_common, 'load_lockss_settings', lambda *a, **k: SETTINGS)
    monkeypatch.setattr(lockss_common, 'fetch_titledb', lambda source: '<lockss-config/>')
    monkeypatch.setattr(lockss_common, 'parse_titledb', lambda xml: AUS)

    st.cache_data.clear()
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    return at


def _labelled(at, prefix):
    return [c for c in at.checkbox if c.key and c.key.startswith(prefix)]


def test_app_renders_without_raising(app):
    assert app.exception == [], [e.value for e in app.exception]


def test_every_node_gets_a_checkbox(app):
    assert len(_labelled(app, 'node_')) == 3


def test_nodes_start_unselected(app):
    assert not any(c.value for c in _labelled(app, 'node_'))


def test_select_all_nodes_checks_every_node(app):
    app.button(key='select_all_nodes').click().run()
    assert all(c.value for c in _labelled(app, 'node_')), (
        'Select All Nodes did not check the node checkboxes'
    )


def test_deselect_all_nodes_clears_every_node(app):
    app.button(key='select_all_nodes').click().run()
    app.button(key='deselect_all_nodes').click().run()
    assert not any(c.value for c in _labelled(app, 'node_'))


def test_select_all_aus_checks_every_shown_au(app):
    app.button(key='select_all_aus').click().run()
    assert all(c.value for c in _labelled(app, 'au_')), (
        'Select All did not check the AU checkboxes'
    )


def test_selecting_everything_enables_submission(app):
    app.button(key='select_all_aus').click().run()
    app.button(key='select_all_nodes').click().run()
    messages = ' '.join(i.value for i in app.info)
    assert 'Ready to push' in messages, f'expected a ready message, got: {messages}'
