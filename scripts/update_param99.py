#!/usr/bin/env python3
"""
Reports each AU's polling agreement across the MDPN network.

Queries the first reachable node for every AU in titledb.xml and prints its
agreements and highest V3 agreement, which is what decides whether an AU's
param.99 (pub_down) can be flipped to true.
"""

import pathlib
import sys
import urllib.parse

import requests
from requests.auth import HTTPBasicAuth

# These scripts sit in scripts/ but import the shared module from the repo
# root, which Python does not put on sys.path when a file is run directly.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from lockss_common import (
    AuEntry,
    ConfigError,
    DiscoveryError,
    LockssSettings,
    discover_nodes,
    fetch_titledb,
    first_reachable,
    load_credentials,
    load_lockss_settings,
    parse_titledb,
)


def encode_auid_for_url(auid: str) -> str:
    """
    Encode an AUID for use in a URL path.

    The AUID already contains percent-escapes, which must be escaped again so
    the node receives them intact. '~' is left alone as the parameter separator.
    """
    return urllib.parse.quote(auid, safe='~')


def get_json(url: str, auth: HTTPBasicAuth, label: str) -> dict | None:
    """GET a JSON resource, treating 404 as 'no data' rather than an error."""
    try:
        response = requests.get(url, auth=auth, timeout=30)
    except requests.RequestException as exc:
        print(f'  Warning: could not fetch {label}: {exc}')
        return None

    if response.status_code == 200:
        return response.json()
    if response.status_code == 404:
        return None
    print(f'  Warning: unexpected status {response.status_code} for {label}')
    return None


def report_au(base_url: str, entry: AuEntry, auth: HTTPBasicAuth) -> None:
    """Print the agreement picture for one AU."""
    encoded = encode_auid_for_url(entry.auid)

    print(f'\nAU: {entry.name}')
    print(f'  AUID: {entry.auid}')
    print(f'  pub_down: {entry.pub_down or "unset"}')

    agreements = get_json(f'{base_url}/auagreements/{encoded}', auth, 'agreements')
    if agreements is None:
        print('  Agreements: AU not found on this node')
    else:
        print(f'  Agreements: {agreements}')

    state = get_json(f'{base_url}/austates/{encoded}', auth, 'state')
    highest = state.get('highestV3Agreement') if state else None
    print(f'  Highest V3 Agreement: {highest if highest is not None else "N/A"}')
    print('-' * 80)


def main() -> int:
    try:
        settings: LockssSettings = load_lockss_settings()
        username, password = load_credentials()
        source = settings.titledb_url
    except ConfigError as exc:
        print(f'Configuration error: {exc}', file=sys.stderr)
        return 2

    auth = HTTPBasicAuth(username, password)

    print(f'Discovering nodes from {settings.xml_url}')
    try:
        nodes = discover_nodes(settings)
        node = first_reachable(nodes, settings, auth=auth)
    except DiscoveryError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1

    print(f'Reading titledb from {source}')
    try:
        entries = parse_titledb(fetch_titledb(source))
    except ConfigError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1

    print(f'Found {len(entries)} AU entries')
    if not entries:
        return 0

    base_url = settings.api_url(node)
    print(f'Querying {node.label or node.ip} ({base_url})\n{"=" * 80}')

    for entry in entries:
        report_au(base_url, entry, auth)

    return 0


if __name__ == '__main__':
    sys.exit(main())
