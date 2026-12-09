"""
Tests for the Streamlit selection UI.

These tests drive the real app through AppTest. AppTest does not model the
browser's own copy of widget state, so the checkboxes a user actually sees
are checked in test_streamlit_browser.py.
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


# ---------------------------------------------------------------------------
# Failing on missing configuration
# ---------------------------------------------------------------------------

def test_missing_credentials_does_not_fall_through(monkeypatch):
    """
    A configuration error must end main(), not fall through to the code that
    uses the data it failed to load.

    ``st.stop()`` only raises inside a Streamlit script run. Run bare -- which
    is what ``python streamlit_app.py`` does -- it returns, so a guard built on
    it alone lets execution continue and the honest 'credentials are missing'
    message gets replaced by an UnboundLocalError.
    """
    import streamlit_app
    from lockss_common import ConfigError

    monkeypatch.setattr(
        streamlit_app, 'load_credentials',
        lambda *a, **k: (_ for _ in ()).throw(ConfigError('no credentials')),
    )

    streamlit_app.main()  # bare mode: must return, not raise


def test_unexpected_pub_down_value_still_renders():
    """
    pub_down is copied out of titledb untouched, so it can hold any string.
    Looking a style up by it must not crash the listing.
    """
    import streamlit_app

    for value in ('False', 'TRUE', 'yes', ''):
        icon, _ = streamlit_app.status_style(value)
        assert icon, f'no status icon for pub_down={value!r}'


def test_bare_mode_refuses_to_run(capsys):
    """
    ``python streamlit_app.py`` must say so and exit, not render.

    Without a Streamlit runtime every st.* call logs a 'missing
    ScriptRunContext' warning, so a full render buries the real advice under
    thousands of lines of noise.
    """
    import streamlit_app

    with pytest.raises(SystemExit) as exit_info:
        streamlit_app.run_from_cli()

    assert exit_info.value.code == 2
    assert 'streamlit run' in capsys.readouterr().err



# ---------------------------------------------------------------------------
# Selection state
# ---------------------------------------------------------------------------
#
# AppTest shows a checkbox with whatever value the server rendered, where a
# browser keeps its own value for a keyed checkbox unless the server pushes a
# new one through st.session_state. So AppTest cannot see a Select All that
# leaves the boxes unchecked; test_streamlit_browser.py covers that. These
# tests cover the selection sets and the counts drawn from them.

def _counts(at):
    return ' '.join(m.value for m in at.markdown if 'selected' in m.value)


def test_unchecking_one_after_select_all_updates_the_count(app):
    app.button(key='select_all_aus').click().run()
    app.checkbox(key='au_Open_One').uncheck().run()
    assert '**1** selected' in _counts(app)
    assert app.checkbox(key='au_Down_One').value


def test_au_and_node_buttons_do_not_affect_each_other(app):
    app.button(key='select_all_nodes').click().run()
    app.button(key='select_all_aus').click().run()
    assert all(c.value for c in _labelled(app, 'au_'))
    assert all(c.value for c in _labelled(app, 'node_'))

    app.button(key='deselect_all_aus').click().run()
    assert not any(c.value for c in _labelled(app, 'au_'))
    assert all(c.value for c in _labelled(app, 'node_')), (
        'Deselect All (AUs) changed the node checkboxes'
    )

    app.button(key='deselect_all_nodes').click().run()
    assert not any(c.value for c in _labelled(app, 'node_'))
    assert '**0** selected' in _counts(app)


def test_selection_survives_filtering(app):
    """An AU hidden by the search box stays selected and stays counted."""
    app.button(key='select_all_aus').click().run()
    app.text_input[0].input('Open').run()
    assert '**2** selected of 1 shown' in _counts(app)
    app.text_input[0].input('').run()
    assert all(c.value for c in _labelled(app, 'au_'))
