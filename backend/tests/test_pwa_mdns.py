"""Host conflict rules, including A/AAAA records; no real LAN advertisements."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
from types import SimpleNamespace
from zeroconf import DNSAddress
from zeroconf.const import _TYPE_A, _CLASS_IN
from zeroconf._utils.time import current_time_millis
import socket
import pytest
from pwa_mdns import check_addresses, HostGuard


def test_conflict_includes_host_records_not_just_service_instance():
    check_addresses([], '192.168.137.1')
    check_addresses(['192.168.137.1'], '192.168.137.1')
    for found in [['192.168.137.2'], ['192.168.137.1','192.168.137.2'], ['fe80::1']]:
        with pytest.raises(ValueError,match='CONFLICT'):check_addresses(found,'192.168.137.1')


def test_guard_stops_on_foreign_address_but_ignores_goodbye_and_own_records():
    conflict=asyncio.Event(); guard=HostGuard('asd-ease-test.local','192.168.137.1',conflict)
    now=current_time_millis()
    def record(ip,ttl):
        return SimpleNamespace(new=DNSAddress('asd-ease-test.local.',_TYPE_A,_CLASS_IN,ttl,socket.inet_aton(ip),created=now))
    guard.async_update_records(None,now,[record('192.168.137.1',30),record('192.168.137.2',0)])
    assert not conflict.is_set()
    guard.async_update_records(None,now,[record('192.168.137.2',30)])
    assert conflict.is_set()
