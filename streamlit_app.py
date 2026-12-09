#!/usr/bin/env python3
"""
Streamlit interface for selecting Archival Units and pushing them to MDPN nodes.

Run with: streamlit run streamlit_app.py
"""

import pathlib
import sys

import requests
import streamlit as st
from requests.auth import HTTPBasicAuth
from streamlit import runtime

from lockss_common import (
    AuEntry,
    ConfigError,
    DiscoveryError,
    discover_nodes,
    fetch_titledb,
    load_credentials,
    load_lockss_settings,
    parse_titledb,
)

APP_TITLE = 'MDPN LOCKSS AU Manager'

# The MDPN logo, vendored from https://mipres.org/ rather than hotlinked: the
# nodes this runs next to are not guaranteed general internet egress, and the
# upstream WordPress upload path is not a stable URL to depend on.
ASSETS = pathlib.Path(__file__).resolve().parent / 'assets'
MDPN_LOGO = ASSETS / 'mdpn-logo.jpg'
MDPN_ICON = ASSETS / 'mdpn-icon.jpg'

STATUS_STYLES = {
    'false': ('🟢', 'ACTIVE'),
    'true': ('🔴', 'DOWN'),
    None: ('🟡', 'UNKNOWN'),
}


def status_bucket(pub_down: str | None) -> str | None:
    """
    Which of the three displayed states an AU's pub_down value falls into.

    pub_down is carried out of titledb untouched, so it can be any string a
    curator typed -- 'False', 'yes', ''. Only a definite 'false' or 'true'
    counts; anything else is unknown. Bucketing in one place keeps the icon,
    the counts and the status filter agreeing with each other.
    """
    return pub_down if pub_down in ('false', 'true') else None


def status_style(pub_down: str | None) -> tuple[str, str]:
    """The icon and label for one AU's pub_down value."""
    return STATUS_STYLES[status_bucket(pub_down)]


# =============================================================================
# Data loading (cached; the props file and catalog change rarely)
# =============================================================================

@st.cache_data(ttl=300)
def load_aus() -> list[AuEntry]:
    return parse_titledb(fetch_titledb(load_lockss_settings().titledb_url))


@st.cache_data(ttl=300)
def load_nodes() -> list[tuple[str, str]]:
    """Return (label, api_url) for each node, cacheable across reruns."""
    settings = load_lockss_settings()
    return [
        (node.label or node.ip, settings.api_url(node))
        for node in discover_nodes(settings)
    ]


def submit_auids_to_node(api_url: str, auids: list[str], auth: HTTPBasicAuth) -> dict:
    """POST a batch of AUIDs to one node. Returns a result record for display."""
    try:
        response = requests.post(
            f'{api_url}/ws/aus/add', json=auids, auth=auth, timeout=60
        )
        return {
            'node': api_url,
            'success': response.ok,
            'status_code': response.status_code,
            'message': response.text[:200] if response.text else 'OK',
        }
    except requests.RequestException as exc:
        return {
            'node': api_url,
            'success': False,
            'status_code': None,
            'message': str(exc),
        }


# =============================================================================
# Streamlit App
# =============================================================================

def render_header() -> None:
    """
    The MDPN logo alongside the app title.

    The logo is decoration: if the file is missing the header still renders,
    because a cosmetic asset should never be able to take the tool down.
    """
    if not MDPN_LOGO.is_file():
        st.title(APP_TITLE)
        st.markdown('Select Archival Units to push to the MDPN network')
        return

    logo_col, title_col = st.columns([1, 5], vertical_alignment='center')
    with logo_col:
        st.image(str(MDPN_LOGO), width=200)
    with title_col:
        st.title(APP_TITLE)
        st.markdown('Select Archival Units to push to the MDPN network')

# =============================================================================
# Selection state
# =============================================================================
#
# The sets in st.session_state.selected_aus / selected_nodes are the one source
# of truth. A checkbox's ``value=`` argument cannot drive it: a keyed checkbox
# keeps its identity across reruns, so the browser keeps showing whatever it
# showed last and sends that back, and Select All would update the set while
# every box stayed unchecked. Writing the box's state into st.session_state
# under its key before drawing it is the one way Streamlit pushes a new value
# to the browser. Clicks reach the sets through callbacks, which run before the
# script, so every count drawn on the page is already up to date.

def _set_selection(selection: str, items: set[str]) -> None:
    st.session_state[selection] = set(items)


def _sync_from_checkbox(selection: str, item: str, key: str) -> None:
    if st.session_state[key]:
        st.session_state[selection].add(item)
    else:
        st.session_state[selection].discard(item)


def selection_checkbox(label: str, *, selection: str, item: str, key: str,
                       help: str | None = None) -> None:
    """A checkbox that shows, and toggles, ``item``'s membership in a selection set."""
    st.session_state[key] = item in st.session_state[selection]
    st.checkbox(
        label, key=key, help=help,
        on_change=_sync_from_checkbox, args=(selection, item, key),
    )


def main():
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon=str(MDPN_ICON) if MDPN_ICON.is_file() else '📚',
        layout='wide',
    )
    render_header()

    st.session_state.setdefault('selected_aus', set())
    st.session_state.setdefault('selected_nodes', set())
    st.session_state.setdefault('show_confirm', False)

    try:
        username, password = load_credentials()
    except ConfigError as exc:
        st.error(f'{exc}')
        return

    try:
        with st.spinner('Reading titledb...'):
            aus = load_aus()
    except ConfigError as exc:
        st.error(f'Could not read titledb: {exc}')
        return

    try:
        with st.spinner('Discovering nodes from the network props file...'):
            nodes = load_nodes()
    except (ConfigError, DiscoveryError) as exc:
        st.error(f'Could not discover nodes: {exc}')
        return

    if not aus:
        st.warning('No AUs found in titledb')
        return

    counts = {'false': 0, 'true': 0, None: 0}
    for au in aus:
        counts[status_bucket(au.pub_down)] += 1

    col1, col2 = st.columns([2, 1])

    # ------------------------------------------------------------------
    # AU selection
    # ------------------------------------------------------------------
    with col1:
        st.subheader(f'Archival Units ({len(aus)} total)')
        st.markdown(
            f'🟢 **Active (pub_down=false):** {counts["false"]} &nbsp;&nbsp; '
            f'🔴 **Down (pub_down=true):** {counts["true"]} &nbsp;&nbsp; '
            f'🟡 **Unknown (no pub_down):** {counts[None]}'
        )

        search_col, filter_col = st.columns([2, 1])
        with search_col:
            search = st.text_input('Search AUs', placeholder='Filter by name or publisher...')
        with filter_col:
            status_filter = st.selectbox(
                'Filter by status',
                ['All', 'Active (pub_down=false)', 'Down (pub_down=true)', 'Unknown (no pub_down)'],
            )

        filtered = aus
        if search:
            needle = search.lower()
            filtered = [
                au for au in filtered
                if needle in au.name.lower() or needle in au.publisher.lower()
            ]

        wanted = {
            'Active (pub_down=false)': 'false',
            'Down (pub_down=true)': 'true',
            'Unknown (no pub_down)': None,
        }.get(status_filter, 'All')
        if wanted != 'All':
            filtered = [au for au in filtered if status_bucket(au.pub_down) == wanted]

        btn1, btn2, btn3 = st.columns([1, 1, 2])
        with btn1:
            st.button(
                'Select All', key='select_all_aus', use_container_width=True,
                on_click=_set_selection,
                args=('selected_aus', {au.name for au in filtered}),
            )
        with btn2:
            st.button(
                'Deselect All', key='deselect_all_aus', use_container_width=True,
                on_click=_set_selection, args=('selected_aus', set()),
            )
        with btn3:
            st.write(
                f'**{len(st.session_state.selected_aus)}** selected '
                f'of {len(filtered)} shown'
            )

        st.markdown('---')

        for au in filtered:
            icon, _ = status_style(au.pub_down)
            cols = st.columns([0.5, 10, 2])
            with cols[0]:
                st.write(icon)
            with cols[1]:
                label = f'**{au.name}**'
                if au.publisher:
                    label += f' — *{au.publisher}*'
                selection_checkbox(
                    label, selection='selected_aus', item=au.name, key=f'au_{au.name}'
                )
            with cols[2]:
                st.caption(f'pub_down={au.pub_down or "N/A"}')

    # ------------------------------------------------------------------
    # Node selection
    # ------------------------------------------------------------------
    with col2:
        st.subheader('Network Nodes')
        st.caption('Discovered from id.initialV3PeerList')

        srv1, srv2 = st.columns(2)
        with srv1:
            st.button(
                'Select All Nodes', key='select_all_nodes', use_container_width=True,
                on_click=_set_selection,
                args=('selected_nodes', {url for _, url in nodes}),
            )
        with srv2:
            st.button(
                'Deselect All Nodes', key='deselect_all_nodes', use_container_width=True,
                on_click=_set_selection, args=('selected_nodes', set()),
            )

        st.markdown('---')

        for label, api_url in nodes:
            selection_checkbox(
                label, selection='selected_nodes', item=api_url,
                key=f'node_{api_url}', help=api_url,
            )

        st.markdown('---')
        st.write(f'**{len(st.session_state.selected_nodes)}** node(s) selected')

    # ------------------------------------------------------------------
    # Submit
    # ------------------------------------------------------------------
    st.markdown('---')

    au_count = len(st.session_state.selected_aus)
    node_count = len(st.session_state.selected_nodes)

    if au_count and node_count:
        st.info(f'Ready to push **{au_count}** AU(s) to **{node_count}** node(s)')
        if st.button('Submit to LOCKSS Nodes', type='primary', use_container_width=True):
            st.session_state.show_confirm = True
    else:
        if not au_count:
            st.warning('Please select at least one AU')
        if not node_count:
            st.warning('Please select at least one node')

    if st.session_state.show_confirm:
        st.warning('**Confirm Submission**')
        st.write(
            f'You are about to push **{au_count}** AU(s) to **{node_count}** '
            f'node(s) in the live preservation network.'
        )

        cancel_col, confirm_col = st.columns(2)
        with cancel_col:
            if st.button('Cancel', use_container_width=True):
                st.session_state.show_confirm = False
                st.rerun()
        with confirm_col:
            if st.button('Confirm & Submit', type='primary', use_container_width=True):
                st.session_state.show_confirm = False

                auids = [
                    au.auid for au in aus if au.name in st.session_state.selected_aus
                ]
                auth = HTTPBasicAuth(username, password)

                results = []
                progress = st.progress(0)
                status = st.empty()

                targets = sorted(st.session_state.selected_nodes)
                for i, api_url in enumerate(targets):
                    status.text(f'Submitting to {api_url}...')
                    results.append(submit_auids_to_node(api_url, auids, auth))
                    progress.progress((i + 1) / len(targets))

                status.empty()
                progress.empty()

                st.subheader('Results')
                for result in results:
                    if result['success']:
                        st.success(
                            f'**{result["node"]}**: Success (HTTP {result["status_code"]})'
                        )
                    else:
                        st.error(f'**{result["node"]}**: Failed — {result["message"]}')


def run_from_cli() -> None:
    """
    Entry point for direct execution.

    ``streamlit run`` sets __name__ to '__main__' just as ``python
    streamlit_app.py`` does, so the guard below cannot tell them apart; only
    the presence of a runtime can. Run bare, Streamlit's widgets do nothing,
    st.stop() does not stop, and every call logs a 'missing ScriptRunContext'
    warning -- thousands of lines that bury the one thing worth saying.
    """
    if not runtime.exists():
        print(
            'streamlit_app.py must be run by Streamlit, not by Python directly:\n'
            '\n    streamlit run streamlit_app.py\n',
            file=sys.stderr,
        )
        raise SystemExit(2)

    main()


if __name__ == '__main__':
    run_from_cli()
