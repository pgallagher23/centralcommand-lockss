#!/usr/bin/env python3
"""
Adds the open AUs listed in titledb.xml to every node in the MDPN network.

Node addresses come from the network's props file (id.initialV3PeerList)
rather than a static list, so a node added to the network is picked up
automatically. Settings and credentials come from the environment or .env.
"""

import pathlib
import sys

import requests
from requests.auth import HTTPBasicAuth

# These scripts sit in scripts/ but import the shared module from the repo
# root, which Python does not put on sys.path when a file is run directly.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from lockss_common import (
    ConfigError,
    DiscoveryError,
    discover_nodes,
    fetch_titledb,
    load_credentials,
    load_lockss_settings,
    parse_titledb,
)


def submit_auids(url: str, auids: list[str], auth: HTTPBasicAuth) -> bool:
    """POST a batch of AUIDs to one node. Returns True on success."""
    try:
        response = requests.post(f'{url}/ws/aus/add', json=auids, auth=auth, timeout=60)
        print(f'  {response.status_code}: {response.text}')
        return response.ok
    except requests.RequestException as exc:
        print(f'  Failed: {exc}')
        return False


def main() -> int:
    try:
        settings = load_lockss_settings()
        username, password = load_credentials()
        source = settings.titledb_url
    except ConfigError as exc:
        print(f'Configuration error: {exc}', file=sys.stderr)
        return 2

    # Discover first: if the node set is unknown there is no point reading the
    # catalog, and the failure surfaces before a wall of AUID output.
    print(f'Discovering nodes from {settings.xml_url}')
    try:
        nodes = discover_nodes(settings)
    except DiscoveryError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
    print(f'{len(nodes)} nodes: {", ".join(n.label or n.ip for n in nodes)}')

    print(f'\nReading titledb from {source}')
    try:
        entries = parse_titledb(fetch_titledb(source))
    except ConfigError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1

    open_aus = [entry for entry in entries if entry.is_open]
    print(f'{len(entries)} AUs in titledb, {len(open_aus)} open for new content')

    if not open_aus:
        print('Nothing to submit.')
        return 0

    auids = [entry.auid for entry in open_aus]
    for entry in open_aus:
        print(f'  {entry.name}: {entry.auid}')

    auth = HTTPBasicAuth(username, password)
    failures = 0
    for node in nodes:
        url = settings.api_url(node)
        print(f'\nSubmitting {len(auids)} AUIDs to {node.label or node.ip} ({url})')
        if not submit_auids(url, auids, auth):
            failures += 1

    print(f'\nDone: {len(nodes) - failures}/{len(nodes)} nodes accepted the batch')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
