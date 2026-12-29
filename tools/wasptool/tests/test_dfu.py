# SPDX-License-Identifier: LGPL-3.0-or-later

import asyncio
import io
import json
import zipfile

import pytest
from bleak.exc import BleakError, BleakGATTProtocolError

from wasptool import dfu


def test_next_address():
    assert dfu.next_address('DD:ED:1A:F1:F1:7A') == 'DD:ED:1A:F1:F1:7B'
    assert dfu.next_address('dd:ed:1a:f1:f1:ff') == 'DD:ED:1A:F1:F2:00'


def test_read_package(tmp_path):
    path = tmp_path / 'micropython.zip'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('manifest.json', json.dumps({'manifest': {'application': {
            'bin_file': 'firmware.bin', 'dat_file': 'firmware.dat'}}}))
        z.writestr('firmware.bin', b'image')
        z.writestr('firmware.dat', b'init')
    assert dfu.read_package(path) == (b'image', b'init')
    # No tag: a package from before the boards were tagged
    assert dfu.package_tag(path) is None
    with zipfile.ZipFile(path, 'a') as z:
        z.writestr('wasp-os.json', json.dumps({'board': 'p8', 'version': '0.4-280-gabcdef0'}))
    assert dfu.package_tag(path) == {'board': 'p8', 'version': '0.4-280-gabcdef0'}
    # The same from a file object, as update passes
    with open(path, 'rb') as f:
        data = io.BytesIO(f.read())
    assert dfu.package_tag(data)['board'] == 'p8'
    assert dfu.read_package(data) == (b'image', b'init')


class FakeBootloader:
    """Answers the way the legacy bootloader does."""

    def __init__(self, updater, fail_validation=False):
        self.updater = updater
        self.fail_validation = fail_validation
        self.image = bytearray()
        self.packets = 0
        self.receiving = False

    def note(self, *data):
        self.updater._notes.put_nowait(bytes(data))

    async def write_gatt_char(self, char, data, response):
        if char == dfu.CONTROL:
            op = data[0]
            if op == dfu.START_DFU:
                self.note(dfu.RESPONSE, op, 1)
            elif op == dfu.INITIALIZE_DFU and data[1] == 1:
                self.note(dfu.RESPONSE, op, 1)
            elif op == dfu.PRN_REQUEST:
                self.interval = int.from_bytes(data[1:3], 'little')
            elif op == dfu.RECEIVE_FIRMWARE_IMAGE:
                self.receiving = True
            elif op == dfu.VALIDATE_FIRMWARE:
                self.note(dfu.RESPONSE, op, 6 if self.fail_validation else 1)
        elif self.receiving:
            self.image += data
            self.packets += 1
            if self.packets % self.interval == 0:
                self.note(dfu.PACKET_RECEIPT,
                          *len(self.image).to_bytes(4, 'little'))
            if len(self.image) == self.size:
                self.note(dfu.RESPONSE, dfu.RECEIVE_FIRMWARE_IMAGE, 1)
        elif len(data) == 12:
            self.size = int.from_bytes(data[8:], 'little')


# 400 bytes is exactly 20 packets, so a receipt comes before the response
@pytest.mark.parametrize('size', (1000, 400, 7))
def test_update(size):
    image = bytes(i % 251 for i in range(size))

    async def go():
        up = dfu.Updater(None, image, b'init')
        up._client = fake = FakeBootloader(up)
        await up.run()
        return fake
    assert asyncio.run(go()).image == image


def test_update_refused_at_first():
    """A bootloader that has just started can refuse the first write."""
    image = b'x' * 100

    async def go():
        up = dfu.Updater(None, image, b'init')
        up._retries = 3
        fake = FakeBootloader(up)
        write = fake.write_gatt_char
        refusals = [BleakError('GATT Protocol Error: Unlikely Error')]
        connects = []

        async def refuse_once(char, data, response):
            if refusals:
                raise refusals.pop()
            await write(char, data, response)

        async def connect(retries, timeout):
            connects.append(retries)
            up._client = fake

        async def close():
            pass
        fake.write_gatt_char = refuse_once
        up._client, up.connect, up.close = fake, connect, close
        await up.run()
        return fake, connects
    fake, connects = asyncio.run(go())
    assert fake.image == image
    assert connects == [3]


@pytest.mark.parametrize('target, code, error, attempts', (
    ('infinitime', 8, dfu.DfuError, 1),
    ('infinitime', 14, BleakGATTProtocolError, 3),
    ('infinitime', 0x80, BleakGATTProtocolError, 3),
    ('bootloader', 8, BleakGATTProtocolError, 3)))
def test_infinitime_refuses(monkeypatch, target, code, error, attempts):
    """Don't retry while over-the-air updates are off: say what to do."""
    async def nothing(*args, **kwargs):
        pass
    tries = []

    async def go():
        up = dfu.Updater(None, b'x', b'init')
        up._retries, up.target = 3, target
        up.connect = up.close = nothing

        async def refuse(*args):
            tries.append(args)
            raise BleakGATTProtocolError(code)
        up._command = refuse
        await up.run()
    monkeypatch.setattr(dfu.asyncio, 'sleep', nothing)
    with pytest.raises(error) as e:
        asyncio.run(go())
    assert len(tries) == attempts
    assert ('Enable over-the-air' in str(e.value)) == (error is dfu.DfuError)


def test_update_failure():
    async def go():
        up = dfu.Updater(None, b'x' * 100, b'init')
        up._client = FakeBootloader(up, fail_validation=True)
        await up.run()
    with pytest.raises(dfu.DfuError, match='operation failed'):
        asyncio.run(go())


def test_image_kind():
    assert dfu.image_kind(dfu.MCUBOOT_MAGIC + b'\0' * 28) == 'mcuboot'
    # A plain image starts with its initial stack pointer, in RAM
    assert dfu.image_kind(b'\x00\x00\x01\x20\x2d\x06\x05\x00') == 'application'
    assert dfu.image_kind(b'') == 'unknown'
    assert dfu.image_kind(b'image') == 'unknown'


@pytest.mark.parametrize('kind, target, refused', (
    ('mcuboot', 'infinitime', False),
    ('application', 'bootloader', False),
    ('mcuboot', 'bootloader', True),
    ('application', 'infinitime', True),
    ('application', 'dfu', True),
    ('unknown', 'bootloader', False),
    ('application', None, False),
))
def test_mismatch(kind, target, refused):
    assert bool(dfu.mismatch(kind, target)) == refused


def test_package_mode(tmp_path):
    path = tmp_path / 'micropython.zip'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('manifest.json', json.dumps({'manifest': {'application': {
            'bin_file': 'firmware.bin', 'dat_file': 'firmware.dat'}}}))
        z.writestr('firmware.bin', b'image')
        z.writestr('firmware.dat', b'init')
    assert dfu.package_mode(path) == (dfu.APPLICATION, 0, 0)
    # A SoftDevice and bootloader package, in nrfutil's two layouts
    for entry in ({'bin_file': 'sd_bl.bin', 'dat_file': 'sd_bl.dat',
                   'info_read_only_metadata': {'bl_size': 22492, 'sd_size': 108232}},
                  {'bin_file': 'sd_bl.bin', 'dat_file': 'sd_bl.dat',
                   'bl_size': 23288, 'sd_size': 147792}):
        path = tmp_path / 'sd_bl.zip'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('manifest.json', json.dumps({'manifest': {'softdevice_bootloader': entry}}))
            z.writestr('sd_bl.bin', b'both')
            z.writestr('sd_bl.dat', b'init')
        assert dfu.package_mode(path) == (dfu.SD_BL, entry.get('sd_size') or 108232,
                                          entry.get('bl_size') or 22492)
        assert dfu.read_package(path) == (b'both', b'init')


@pytest.mark.parametrize('kind, target, refused', (
    ('softdevice_bootloader', 'atc', False),
    ('softdevice_bootloader', 'bootloader', False),
    ('softdevice_bootloader', 'infinitime', True),
    ('application', 'atc', True),
    ('mcuboot', 'atc', True),
))
def test_mismatch_sd_bl(kind, target, refused):
    assert bool(dfu.mismatch(kind, target)) == refused


def test_find(monkeypatch):
    from types import SimpleNamespace as NS

    def seen(name, address):
        return (NS(name=name, address=address),
                NS(local_name=name, service_uuids=[dfu.DFU_SERVICE]))
    watches = [seen('InfiniTime', 'C7:00:00:00:00:05'),
               seen('P8DFU', 'C7:00:00:00:00:02'),
               seen('PineDFU', '6E400001-B5A3-F393-E0A9-E50E24DCCA9E')]

    async def find_device_by_filter(match, timeout):
        return next((d for d, a in watches if match(d, a)), None)
    monkeypatch.setattr(dfu.BleakScanner, 'find_device_by_filter',
                        find_device_by_filter)

    def find(target):
        return asyncio.run(dfu.find(target))[0].name
    assert find(None) == 'InfiniTime'
    # A name or a macOS identifier finds that watch, not the first one
    assert find('P8DFU') == 'P8DFU'
    assert find('6e400001-b5a3-f393-e0a9-e50e24dcca9e') == 'PineDFU'
    # The address it has when running wasp-os, or in the bootloader
    assert find('C7:00:00:00:00:01') == find('C7:00:00:00:00:02') == 'P8DFU'
    with pytest.raises(dfu.DfuError, match='Cannot find K9DFU'):
        find('K9DFU')
