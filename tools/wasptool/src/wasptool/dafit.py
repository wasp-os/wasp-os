# SPDX-License-Identifier: LGPL-3.0-or-later
"""Install a bootloader over the stock Da Fit firmware.

The Colmi P8 and its relatives ship with Da Fit's firmware, which takes
an update over its own protocol (documented by atc1441): the host asks
the watch to enter update mode, giving the size, the watch restarts and
asks for the image block by block, checks a CRC of the whole and, on a
second command, restarts into its bootloader to install it. Sending it
atc1441's hacked bootloader image is the first step from the stock
firmware to wasp-os; from then on the watch speaks Nordic DFU
(:mod:`wasptool.dfu`).
"""

import asyncio
import logging

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

SERVICE = '0000feea-0000-1000-8000-00805f9b34fb'
COMMAND = '0000fee2-0000-1000-8000-00805f9b34fb'    # host to watch
STATUS = '0000fee3-0000-1000-8000-00805f9b34fb'     # watch to host
DATA = '0000fee5-0000-1000-8000-00805f9b34fb'       # the image
MODEL = '00002a24-0000-1000-8000-00805f9b34fb'      # 'DFU=0' or 'DFU=1'

DFU_MODE = 0x63
BLOCK = 256
CHUNK = 20
# The stock firmware keeps the update in its external flash: at least
# 64 KiB (padded with 0xff), at most 188 KiB
MIN_SIZE = 0x10000
MAX_SIZE = 0x2f000
RESTART = 7.0       # seconds the watch takes to come back in update mode

log = logging.getLogger(__name__)


class DafitError(Exception):
    pass


def crc16(data, crc=0xfeea):
    """CRC-16/CCITT of data, starting from the protocol's value."""
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xffff
    return crc


def command(kind, payload=b''):
    """A command for the watch: start bytes, total length, kind, payload."""
    return bytes((0xfe, 0xea, 0x10, len(payload) + 5, kind)) + payload


def frame(block):
    """A block of the image as the watch wants it: start byte, CRC of the
    block, its length (mod 256), the block."""
    return (bytes((0xfe,)) + crc16(block).to_bytes(2, 'big')
            + bytes((len(block) & 0xff,)) + block)


def padded(image):
    """The image, padded to the minimum size the firmware accepts."""
    if len(image) > MAX_SIZE:
        raise DafitError(f'The image is {len(image)} bytes, more than the '
                         f'{MAX_SIZE} the watch can take')
    return image + b'\xff' * (MIN_SIZE - len(image))


class Status:
    """Reassembles the watch's status notifications, which may arrive in
    pieces, into (kind, value) events: ('block', n) when it asks for block
    n, ('done', crc) when it has everything."""

    def __init__(self):
        self._buf = bytearray()
        self.events = asyncio.Queue()

    def feed(self, data):
        if data[:3] == b'\xfe\xea\x10':
            self._buf = bytearray(data)
        else:
            self._buf += data
        if len(self._buf) < 4 or len(self._buf) < self._buf[3]:
            return
        msg = bytes(self._buf)
        self._buf = bytearray()
        if msg[4] != DFU_MODE:
            log.debug('Ignoring %s', msg.hex())
        elif msg[3] == 9 and msg[5:7] == b'\xff\xff':
            self.events.put_nowait(('done', int.from_bytes(msg[7:9], 'big')))
        elif msg[3] == 7:
            self.events.put_nowait(('block', int.from_bytes(msg[5:7], 'big')))
        else:
            log.debug('Ignoring %s', msg.hex())


def matches(device, adv, target=None):
    if target:
        return target.upper() in (n.upper() for n in (
                device.address, device.name, adv.local_name) if n)
    return SERVICE in adv.service_uuids


async def find(target=None, timeout=15.0):
    """A watch on the stock firmware: by name or address, or any.

    An address is taken as it is, without a scan: a watch that is
    connected already, by another program, does not advertise.
    """
    if target and (target.count(':') == 5 or target.count('-') == 4):
        return target
    device = await BleakScanner.find_device_by_filter(
            lambda d, a: matches(d, a, target), timeout=timeout)
    if device is None:
        raise DafitError('Cannot find a watch on the stock Da Fit firmware'
                         + (f' called {target}' if target else ''))
    return device


class Flasher:
    def __init__(self, device, image, progress=None):
        self.device = device
        self.image = padded(image)
        self.progress = progress
        self.status = Status()

    async def _client(self, timeout):
        client = BleakClient(self.device)
        await client.connect(timeout=timeout)
        return client

    async def run(self, timeout=10.0):
        """Send the image and have the watch install it."""
        image = self.image
        blocks = (len(image) + BLOCK - 1) // BLOCK

        # Into update mode, unless the watch is there already from an
        # earlier, interrupted attempt
        client = await self._client(timeout)
        try:
            model = bytes(await client.read_gatt_char(MODEL))
            if model != b'DFU=1':
                log.info('Switching the watch to update mode')
                await client.write_gatt_char(
                        COMMAND, command(DFU_MODE, len(image).to_bytes(4, 'big')),
                        response=True)
        finally:
            await client.disconnect()
        if model != b'DFU=1':
            await asyncio.sleep(RESTART)
            address = getattr(self.device, 'address', self.device)
            self.device = await find(address, timeout + 5)

        client = await self._client(timeout)
        try:
            await client.start_notify(STATUS, lambda c, d: self.status.feed(d))
            if bytes(await client.read_gatt_char(MODEL)) != b'DFU=1':
                raise DafitError('The watch did not enter update mode')
            while True:
                try:
                    kind, value = await asyncio.wait_for(
                            self.status.events.get(), timeout)
                except TimeoutError:
                    raise DafitError('The watch stopped asking for blocks') from None
                if kind == 'done':
                    if value != crc16(image):
                        raise DafitError(f'The watch has a CRC of {value:#06x} '
                                         f'for the image, not {crc16(image):#06x}')
                    break
                if value >= blocks:
                    raise DafitError(f'The watch asked for block {value} of {blocks}')
                packet = frame(image[value * BLOCK:(value + 1) * BLOCK])
                for i in range(0, len(packet), CHUNK):
                    await client.write_gatt_char(DATA, packet[i:i + CHUNK],
                                                 response=False)
                    # Without a pause between the writes the watch asks for
                    # the same block again
                    await asyncio.sleep(0.001)
                if self.progress:
                    self.progress(min((value + 1) * BLOCK, len(image)), len(image))
            log.info('Image received: restarting the watch into its bootloader')
            try:
                await client.write_gatt_char(COMMAND, command(DFU_MODE, bytes(4)),
                                             response=True)
            except (BleakError, OSError):
                pass    # it restarts before it answers
        finally:
            try:
                await client.disconnect()
            except (BleakError, OSError):
                pass
