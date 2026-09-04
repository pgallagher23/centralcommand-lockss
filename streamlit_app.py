#!/usr/bin/env python3
"""
Streamlit interface for selecting Archival Units and pushing them to MDPN nodes.

Run with: streamlit run streamlit_app.py
"""

import requests
import streamlit as st
from requests.auth import HTTPBasicAuth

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

STATUS_STYLES = {
    'false': ('🟢', 'ACTIVE'),
    'true': ('🔴', 'DOWN'),
    None: ('🟡', 'UNKNOWN'),
}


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

def main():
    st.set_page_config(page_title='LOCKSS AU Manager', page_icon='📚', layout='wide')
    st.title('LOCKSS AU Manager')
    st.markdown('Select Archival Units to push to the MDPN network')

    st.session_state.setdefault('selected_aus', set())
    st.session_state.setdefault('selected_nodes', set())
    st.session_state.setdefault('show_confirm', False)

    try:
        username, password = load_credentials()
    except ConfigError as exc:
        st.error(f'{exc}')
        st.stop()

    try:
        with st.spinner('Reading titledb...'):
            aus = load_aus()
    except ConfigError as exc:
        st.error(f'Could not read titledb: {exc}')
        st.stop()

    try:
        with st.spinner('Discovering nodes from the network props file...'):
            nodes = load_nodes()
    except (ConfigError, DiscoveryError) as exc:
        st.error(f'Could not discover nodes: {exc}')
        st.stop()

    if not aus:
        st.warning('No AUs found in titledb')
        return

    counts = {
        state: sum(1 for au in aus if au.pub_down == state)
        for state in ('false', 'true', None)
    }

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
            filtered = [au for au in filtered if au.pub_down == wanted]

        btn1, btn2, btn3 = st.columns([1, 1, 2])
        with btn1:
            if st.button('Select All', key='select_all_aus', use_container_width=True):
                st.session_state.selected_aus = {au.name for au in filtered}
                st.rerun()
        with btn2:
            if st.button('Deselect All', key='deselect_all_aus', use_container_width=True):
                st.session_state.selected_aus = set()
                st.rerun()
        with btn3:
            st.write(
                f'**{len(st.session_state.selected_aus)}** selected '
                f'of {len(filtered)} shown'
            )

        st.markdown('---')

        for au in filtered:
            icon, _ = STATUS_STYLES[au.pub_down]
            cols = st.columns([0.5, 10, 2])
            with cols[0]:
                st.write(icon)
            with cols[1]:
                label = f'**{au.name}**'
                if au.publisher:
                    label += f' — *{au.publisher}*'
                if st.checkbox(
                    label, value=au.name in st.session_state.selected_aus, key=f'au_{au.name}'
                ):
                    st.session_state.selected_aus.add(au.name)
                else:
                    st.session_state.selected_aus.discard(au.name)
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
            if st.button('Select All Nodes', key='select_all_nodes', use_container_width=True):
                st.session_state.selected_nodes = {url for _, url in nodes}
                st.rerun()
        with srv2:
            if st.button('Deselect All Nodes', key='deselect_all_nodes', use_container_width=True):
                st.session_state.selected_nodes = set()
                st.rerun()

        st.markdown('---')

        for label, api_url in nodes:
            if st.checkbox(
                label,
                value=api_url in st.session_state.selected_nodes,
                key=f'node_{api_url}',
                help=api_url,
            ):
                st.session_state.selected_nodes.add(api_url)
            else:
                st.session_state.selected_nodes.discard(api_url)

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


if __name__ == '__main__':
    main()
