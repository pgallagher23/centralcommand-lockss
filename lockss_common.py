#!/usr/bin/env python3
"""
Shared helpers for the MDPN LOCKSS tooling.

Covers the things scripts/add_aus_to_nodes.py, scripts/update_param99.py and
streamlit_app.py all need: reading configuration and credentials from the
environment, discovering the network's nodes from its props file, generating
AUIDs, and parsing titledb.xml.
"""

from __future__ import annotations

import os
import pathlib
import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import requests
from dotenv import dotenv_values
from lockss.pybasic.auidutil import AuidGenerator

# The props-file property that lists the network's nodes.
PEER_LIST_PROPERTY = 'id.initialV3PeerList'

DEFAULT_LOCKSS_XML_URL = 'https://props.mipres.org/lockss.xml'
DEFAULT_API_SCHEME = 'http'
DEFAULT_API_PORT = 24620

USERNAME_VAR = 'LOCKSS_USERNAME'
PASSWORD_VAR = 'LOCKSS_PASSWORD'
XML_URL_VAR = 'LOCKSS_XML_URL'
API_SCHEME_VAR = 'LOCKSS_API_SCHEME'
API_PORT_VAR = 'LOCKSS_API_PORT'
TITLEDB_URL_VAR = 'LOCKSS_TITLEDB_URL'

SETTING_VARS = (
    USERNAME_VAR,
    PASSWORD_VAR,
    XML_URL_VAR,
    API_SCHEME_VAR,
    API_PORT_VAR,
    TITLEDB_URL_VAR,
)

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent
DEFAULT_ENV_FILE = PROJECT_ROOT / '.env'


class ConfigError(RuntimeError):
    """Raised when required configuration or credentials are missing or unusable."""


class DiscoveryError(RuntimeError):
    """Raised when the network's node list cannot be retrieved or is unusable."""


# ---------------------------------------------------------------------------
# Configuration and credentials
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LockssSettings:
    """
    Where to find the network's props file and catalog, and how to reach each
    node's API.

    ``titledb_url`` defaults to empty only so the other fields can be set
    positionally in tests; :func:`load_lockss_settings` never returns one
    without it.
    """

    xml_url: str = DEFAULT_LOCKSS_XML_URL
    api_scheme: str = DEFAULT_API_SCHEME
    api_port: int = DEFAULT_API_PORT
    titledb_url: str = ''

    def api_url(self, node: LockssNode) -> str:
        """The REST API base URL for one node."""
        return api_base_url(node, scheme=self.api_scheme, port=self.api_port)


def _env_values(env_file: os.PathLike | str) -> dict[str, str]:
    """
    Read every LOCKSS_* value, with real environment variables taking
    precedence over the .env file.

    That precedence lets a systemd unit or container inject configuration
    directly, and it applies to settings and credentials alike so there is only
    one rule to remember.
    """
    from_file = dotenv_values(env_file) if pathlib.Path(env_file).is_file() else {}

    return {
        var: os.environ.get(var) or from_file.get(var) or ''
        for var in SETTING_VARS
    }


def load_lockss_settings(
    env_file: os.PathLike | str = DEFAULT_ENV_FILE,
) -> LockssSettings:
    """
    Read the network settings from the environment, falling back to MDPN
    defaults for everything except the catalog URL.

    ``LOCKSS_TITLEDB_URL`` deliberately has no default: it decides which
    catalog gets pushed to a live preservation network, so it must be stated
    rather than guessed.
    """
    values = _env_values(env_file)

    raw_port = values[API_PORT_VAR] or DEFAULT_API_PORT
    try:
        api_port = int(raw_port)
    except ValueError as exc:
        raise ConfigError(
            f'{API_PORT_VAR} must be a port number, got {raw_port!r}'
        ) from exc

    titledb_url = values[TITLEDB_URL_VAR].strip()
    if not titledb_url:
        raise ConfigError(
            f'{TITLEDB_URL_VAR} is not set. Set it in {env_file} or export it '
            f'in the environment. See .env.example.'
        )

    return LockssSettings(
        xml_url=values[XML_URL_VAR].strip() or DEFAULT_LOCKSS_XML_URL,
        api_scheme=values[API_SCHEME_VAR].strip() or DEFAULT_API_SCHEME,
        api_port=api_port,
        titledb_url=titledb_url,
    )


def load_credentials(env_file: os.PathLike | str = DEFAULT_ENV_FILE) -> tuple[str, str]:
    """
    Load the LOCKSS API username and password.

    Real environment variables take precedence over the .env file so that
    container and systemd deployments can inject credentials directly.
    """
    values = _env_values(env_file)

    missing = [
        var for var in (USERNAME_VAR, PASSWORD_VAR) if not values[var]
    ]
    if missing:
        raise ConfigError(
            f"Missing LOCKSS credentials: {', '.join(missing)}. "
            f'Set them in {env_file} or export them in the environment. See .env.example.'
        )

    return values[USERNAME_VAR], values[PASSWORD_VAR]


# ---------------------------------------------------------------------------
# Node discovery
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LockssNode:
    """One LOCKSS node as advertised in the network's initialV3PeerList."""

    ip: str
    lcap_port: int
    label: str | None = None


def parse_peer_list(xml_content: str) -> list[LockssNode]:
    """
    Extract the network's nodes from the id.initialV3PeerList property of a
    LOCKSS props file.

    Peer identities look like ``TCP:[192.0.2.1]:9729``. Each is optionally
    preceded by an XML comment naming the node, which is captured as its label.
    Duplicate identities are collapsed, keeping the first occurrence's label.

    The search is scoped to the peer-list property, so a peer identity written
    in some other property is not mistaken for a node in this network.
    """
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.fromstring(xml_content, parser=parser)

    peer_list = root.find(f".//property[@name='{PEER_LIST_PROPERTY}']")
    if peer_list is None:
        raise ValueError(f"No <property name='{PEER_LIST_PROPERTY}'> found in props file")

    nodes: list[LockssNode] = []
    pending_label = None

    for element in peer_list.iter():
        if element.tag is ET.Comment:
            pending_label = (element.text or '').strip() or None
        elif element.tag == 'value':
            node = _parse_identity((element.text or '').strip(), pending_label)
            if node is not None and not any(
                known.ip == node.ip and known.lcap_port == node.lcap_port
                for known in nodes
            ):
                nodes.append(node)
            pending_label = None

    return nodes


def _parse_identity(identity: str, label: str | None) -> LockssNode | None:
    """Parse a ``TCP:[host]:port`` peer identity. Returns None if unrecognized."""
    if not identity.startswith('TCP:[') or ']:' not in identity:
        return None
    host, _, port = identity[len('TCP:['):].partition(']:')
    if not host or not port.isdigit():
        return None
    return LockssNode(ip=host, lcap_port=int(port), label=label)


def api_base_url(
    node: LockssNode,
    scheme: str = DEFAULT_API_SCHEME,
    port: int = DEFAULT_API_PORT,
) -> str:
    """
    Build the REST API base URL for a node.

    The props file advertises each node's LCAPv3 port (9729), which is not the
    port the REST API listens on, so the API port comes from configuration.
    """
    return f'{scheme}://{node.ip}:{port}'


def discover_nodes(settings: LockssSettings | None = None) -> list[LockssNode]:
    """
    Fetch the network's props file and return its nodes.

    There is deliberately no cache and no configured fallback list: if the props
    file cannot be read, the node set is unknown and the run stops rather than
    acting on a stale list.
    """
    settings = settings or load_lockss_settings()

    try:
        response = requests.get(settings.xml_url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise DiscoveryError(
            f'Could not fetch the LOCKSS props file at {settings.xml_url}: {exc}'
        ) from exc

    try:
        nodes = parse_peer_list(response.text)
    except (ET.ParseError, ValueError) as exc:
        raise DiscoveryError(
            f'Could not parse the LOCKSS props file at {settings.xml_url}: {exc}'
        ) from exc

    if not nodes:
        raise DiscoveryError(
            f'The {PEER_LIST_PROPERTY} at {settings.xml_url} lists no nodes.'
        )

    return nodes


def first_reachable(
    nodes: list[LockssNode],
    settings: LockssSettings,
    auth=None,
    timeout: int = 5,
) -> LockssNode:
    """
    Return the first node whose REST API answers.

    An authentication failure counts as reachable: the node is up and the
    problem is the credentials, which is worth surfacing rather than masking by
    silently moving on to the next node.
    """
    for node in nodes:
        try:
            response = requests.get(
                f'{settings.api_url(node)}/status', auth=auth, timeout=timeout
            )
        except requests.RequestException:
            continue
        if response.status_code < 500:
            return node

    raise DiscoveryError(
        f'No LOCKSS node answered on port {settings.api_port} '
        f'(tried {len(nodes)}: {", ".join(n.label or n.ip for n in nodes)})'
    )


# ---------------------------------------------------------------------------
# AUID generation
# ---------------------------------------------------------------------------

def encode_auid_component(value: str) -> str:
    """
    URL-encode one AUID component.

    lockss-pybasic's own encoder follows RFC 3986 and leaves periods unencoded,
    but the LOCKSS REST API rejects AUIDs built that way: it wants periods as
    %2E and every hex digit uppercased.
    """
    if not value:
        return ''
    encoded = urllib.parse.quote_plus(value, safe='').replace('.', '%2E')
    return re.sub(r'%([0-9a-fA-F]{2})', lambda m: f'%{m.group(1).upper()}', encoded)


# Applied once, here, so every caller generates AUIDs the same way. Each script
# used to patch this for itself, which is how the implementations diverged.
AuidGenerator.encode_component = staticmethod(encode_auid_component)


def generate_auid(plugin: str, params: dict[str, str]) -> str:
    """
    Build an AUID from a plugin ID and its definitional parameters.

    Format: ``plugin|key&param1~value1&param2~value2``, parameters sorted by key.
    """
    return AuidGenerator.generate_auid(plugin, params)


# ---------------------------------------------------------------------------
# titledb
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AuEntry:
    """One Archival Unit as described in titledb.xml."""

    name: str
    plugin: str
    params: dict[str, str] = field(default_factory=dict)
    publisher: str = ''
    pub_down: str | None = None

    @property
    def auid(self) -> str:
        return generate_auid(self.plugin, self.params)

    @property
    def is_open(self) -> bool:
        """True when the AU still accepts new content (pub_down is 'false')."""
        return self.pub_down == 'false'


def fetch_titledb(source: str) -> str:
    """Read titledb.xml from an http(s) URL or a local filesystem path."""
    if source.startswith(('http://', 'https://')):
        try:
            response = requests.get(source, timeout=30)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise ConfigError(f'Could not fetch titledb from {source}: {exc}') from exc
        return response.text

    try:
        return pathlib.Path(source).read_text(encoding='utf-8')
    except OSError as exc:
        raise ConfigError(f'Could not read titledb at {source}: {exc}') from exc


def parse_titledb(xml_content: str) -> list[AuEntry]:
    """
    Parse titledb.xml and return every AU that declares both a plugin and
    parameters; anything else cannot yield an AUID.

    ``pub_down`` is carried through untouched rather than filtered here, so
    callers can decide whether they want open AUs, closed ones, or all of them.
    """
    root = ET.fromstring(xml_content)
    entries = []

    for au in root.findall('.//property'):
        name = au.get('name')
        if not name:
            continue

        plugin, publisher, pub_down = None, '', None
        params: dict[str, str] = {}

        for child in au.findall('property'):
            cname, cvalue = child.get('name'), child.get('value')

            if cname == 'plugin':
                plugin = cvalue
            elif cname == 'attributes.publisher':
                publisher = cvalue or ''
            elif cname and cname.startswith('param.'):
                pdata = {p.get('name'): p.get('value') for p in child.findall('property')}
                key, value = pdata.get('key'), pdata.get('value')
                if key == 'pub_down':
                    # A status marker, not a definitional parameter: it must stay
                    # out of params or it would change every AUID.
                    pub_down = value
                elif key and value:
                    params[key] = value

        if plugin and params:
            entries.append(
                AuEntry(
                    name=name,
                    plugin=plugin,
                    params=params,
                    publisher=publisher,
                    pub_down=pub_down,
                )
            )

    return entries
