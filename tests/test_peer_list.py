"""Tests for parsing LOCKSS node identities out of a props lockss.xml."""

import pathlib

import pytest

from lockss_common import LockssNode, parse_peer_list

FIXTURES = pathlib.Path(__file__).parent / 'fixtures'


@pytest.fixture
def lockss_xml() -> str:
    return (FIXTURES / 'lockss.xml').read_text(encoding='utf-8')


def test_extracts_every_peer_in_the_list(lockss_xml):
    nodes = parse_peer_list(lockss_xml)
    assert [n.ip for n in nodes] == [
        '141.218.39.2',
        '198.108.218.91',
        '216.157.209.77',
        '198.110.194.114',
        '164.76.208.54',
        '171.66.236.11',
    ]


def test_captures_the_lcap_port(lockss_xml):
    nodes = parse_peer_list(lockss_xml)
    assert {n.lcap_port for n in nodes} == {9729}


def test_labels_each_peer_from_its_preceding_comment(lockss_xml):
    nodes = parse_peer_list(lockss_xml)
    labels = {n.ip: n.label for n in nodes}
    assert labels['141.218.39.2'] == 'lockss.library.wmich.edu'
    assert labels['198.108.218.91'] == 'TADL'
    assert labels['216.157.209.77'] == 'MSU/CADL'


def test_ignores_peer_identities_outside_the_peer_list_property():
    """A TCP identity in an unrelated property must not be treated as a node."""
    xml = """<lockss-config>
      <property name="org.lockss">
        <property name="some.other.peers">
          <list><value>TCP:[10.0.0.99]:9729</value></list>
        </property>
        <property name="id.initialV3PeerList">
          <list><value>TCP:[10.0.0.1]:9729</value></list>
        </property>
      </property>
    </lockss-config>"""
    assert [n.ip for n in parse_peer_list(xml)] == ['10.0.0.1']


def test_collapses_duplicate_peers_keeping_first_label():
    xml = """<lockss-config>
      <property name="id.initialV3PeerList">
        <list>
          <!--primary-->
          <value>TCP:[10.0.0.1]:9729</value>
          <!--duplicate-->
          <value>TCP:[10.0.0.1]:9729</value>
        </list>
      </property>
    </lockss-config>"""
    nodes = parse_peer_list(xml)
    assert nodes == [LockssNode(ip='10.0.0.1', lcap_port=9729, label='primary')]


def test_skips_identities_that_are_not_tcp_peers():
    xml = """<lockss-config>
      <property name="id.initialV3PeerList">
        <list>
          <value>UDP:[10.0.0.5]:9729</value>
          <value>TCP:[10.0.0.1]:9729</value>
        </list>
      </property>
    </lockss-config>"""
    assert [n.ip for n in parse_peer_list(xml)] == ['10.0.0.1']


def test_raises_when_the_props_file_has_no_peer_list():
    xml = '<lockss-config><property name="org.lockss"/></lockss-config>'
    with pytest.raises(ValueError, match='initialV3PeerList'):
        parse_peer_list(xml)


def test_peer_without_a_comment_has_no_label():
    xml = """<lockss-config>
      <property name="id.initialV3PeerList">
        <list><value>TCP:[10.0.0.1]:9729</value></list>
      </property>
    </lockss-config>"""
    assert parse_peer_list(xml)[0].label is None
