# SPDX-License-Identifier: LGPL-3.0-or-later

from types import SimpleNamespace as NS

from wasptool.ble import DAFIT_SERVICE, DFU_SERVICE, NUS_SERVICE, matches, state


def device(address='DD:ED:1A:F1:F1:7A', name='mpus', uuids=(NUS_SERVICE,)):
    return (NS(address=address, name=name),
            NS(local_name=name, service_uuids=list(uuids)))


def test_any_watch():
    assert matches(*device())
    # BlueZ sometimes leaves out the service UUIDs: the name will do
    assert matches(*device(uuids=()))
    assert matches(*device(name='MyWatch'))
    assert not matches(*device(name='MX Master 3S', uuids=()))


def test_by_address_or_name():
    assert matches(*device(), target='dd:ed:1a:f1:f1:7a')
    assert not matches(*device(), target='DD:ED:1A:F1:F1:7B')
    assert matches(*device(name='MyWatch'), target='MyWatch')
    assert not matches(*device(), target='MyWatch')


def test_state():
    assert state(*device()) == 'wasp-os'
    assert state(*device(name='PineDFU', uuids=(DFU_SERVICE,))) == 'bootloader'
    assert state(*device(name='P8DFU', uuids=(DFU_SERVICE,))) == 'bootloader'
    assert state(*device(name='InfiniTime', uuids=(DFU_SERVICE,))) == 'infinitime'
    # BlueZ left out the UUIDs: the names still tell
    assert state(*device(name='PineDFU', uuids=())) == 'bootloader'
    assert state(*device(name='InfiniTime', uuids=())) == 'infinitime'
    assert state(*device(name='PINE DFU', uuids=(DFU_SERVICE,))) == 'dfu'
    assert state(*device(name='MX Master 3S', uuids=())) is None
    # Only a running wasp-os is a console to talk to
    assert not matches(*device(name='InfiniTime', uuids=(DFU_SERVICE,)))


def test_more_states():
    assert state(*device(name='ATCdfu', uuids=(DFU_SERVICE,))) == 'atc'
    assert state(*device(name='P8b', uuids=(DAFIT_SERVICE,))) == 'dafit'
