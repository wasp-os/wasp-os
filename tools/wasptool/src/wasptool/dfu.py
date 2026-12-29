# SPDX-License-Identifier: LGPL-3.0-or-later AND Apache-2.0
"""Firmware updates over Bluetooth, with Nordic's legacy DFU protocol.

This is the protocol the PineTime bootloader speaks. Based on
tools/ota-dfu in wasp-os, which comes from foldedtoad's Python nRF5 OTA
DFU controller (Apache-2.0).
"""

import asyncio
import json
import logging
import zipfile

from bleak import BleakClient, BleakScanner
from bleak.exc import (BleakError, BleakGATTProtocolError,
                       BleakGATTProtocolErrorCode)

from . import ble
from .ble import DFU_SERVICE

# The start of an image for MCUboot, InfiniTime's bootloader: the
# reloader that installs wasp-bootloader is one. wasp-bootloader takes
# plain images, which start with the initial stack pointer, in RAM.
MCUBOOT_MAGIC = b'\x3d\xb8\xf3\x96'
CONTROL = '00001531-1212-efde-1523-785feabcd123'
PACKET = '00001532-1212-efde-1523-785feabcd123'

START_DFU = 1
INITIALIZE_DFU = 2
RECEIVE_FIRMWARE_IMAGE = 3
VALIDATE_FIRMWARE = 4
ACTIVATE_IMAGE_AND_RESET = 5
PRN_REQUEST = 8
RESPONSE = 16
PACKET_RECEIPT = 17

RESULTS = {1: 'success', 2: 'invalid state', 3: 'not supported',
           4: 'data size exceeds limits', 5: 'CRC error',
           6: 'operation failed'}

STEPS = {START_DFU: 'starting', INITIALIZE_DFU: 'sending the init packet',
         RECEIVE_FIRMWARE_IMAGE: 'receiving the image',
         VALIDATE_FIRMWARE: 'validating the image'}

# InfiniTime answers this while over-the-air updates are off in its settings
NOT_ALLOWED = BleakGATTProtocolErrorCode.INSUFFICIENT_AUTHORIZATION
OTA_DISABLED = ('InfiniTime refused the update. Enable over-the-air updates '
                'in the settings on the watch, and try again')

# What a package updates: the program mode of START_DFU
SOFTDEVICE = 1
BOOTLOADER = 2
SD_BL = 3
APPLICATION = 4
MODES = {'softdevice': SOFTDEVICE, 'bootloader': BOOTLOADER,
         'softdevice_bootloader': SD_BL, 'application': APPLICATION}
PIECE = 20
# A packet receipt every 20 packets: measured on a PineTime, going from 5
# to 20 cut a full update by about a third
RECEIPT_INTERVAL = 20

log = logging.getLogger(__name__)


class DfuError(Exception):
    pass


def package_tag(path):
    """The board and version a wasp-os package was built for, from its
    wasp-os.json, or None for a package without one (built before
    December 2026, or not by wasp-os)."""
    if hasattr(path, 'seek'):
        path.seek(0)
    with zipfile.ZipFile(path) as z:
        if 'wasp-os.json' not in z.namelist():
            return None
        return json.loads(z.read('wasp-os.json'))


def _manifest(z):
    """The one entry of the package's manifest: (what, its details)."""
    try:
        manifest = json.loads(z.read('manifest.json'))['manifest']
    except KeyError:
        return 'application', {}
    for what in MODES:
        if what in manifest:
            return what, manifest[what]
    return 'application', {}


def read_package(path):
    """The image and init packet from a DFU zip."""
    if hasattr(path, 'seek'):
        path.seek(0)
    with zipfile.ZipFile(path) as z:
        what, entry = _manifest(z)
        try:
            bin_name, dat_name = entry['bin_file'], entry['dat_file']
        except KeyError:
            names = z.namelist()
            bin_name = next(n for n in names if n.endswith('.bin'))
            dat_name = next(n for n in names if n.endswith('.dat'))
        return z.read(bin_name), z.read(dat_name)


def package_mode(path):
    """What a DFU zip updates: (mode, SoftDevice size, bootloader size).

    An application package is wasp-os-<board>-<version>.zip. A SoftDevice
    and bootloader package, such as
    bootloader-daflasher-<board>-<version>.zip, carries the sizes of the
    two in its manifest.
    """
    if hasattr(path, 'seek'):
        path.seek(0)
    with zipfile.ZipFile(path) as z:
        what, entry = _manifest(z)
    sizes = entry.get('info_read_only_metadata', entry)
    return (MODES[what], int(sizes.get('sd_size', 0)),
            int(sizes.get('bl_size', 0)))


def image_kind(image):
    """'mcuboot' for an image InfiniTime's bootloader takes, 'application'
    for one wasp-bootloader takes, or 'unknown'."""
    if image[:4] == MCUBOOT_MAGIC:
        return 'mcuboot'
    if len(image) >= 4 and image[3] == 0x20:
        return 'application'
    return 'unknown'


def mismatch(kind, target):
    """Why an image of this kind must not go to this target, or None."""
    if kind == 'softdevice_bootloader':
        if target == 'infinitime':
            return ('This is a SoftDevice and bootloader package, which '
                    "InfiniTime's bootloader cannot take: send "
                    'reloader-mcuboot-<board>-<version>.zip instead')
        return None
    if target == 'atc':
        return ("atc1441's bootloader is a step on the way from the stock "
                'firmware: send it FitBootloaderDFU2.0.1.zip, then '
                'bootloader-daflasher-<board>-<version>.zip, before the '
                'firmware')
    if kind == 'mcuboot' and target == 'bootloader':
        return ('This is a reloader for a watch running InfiniTime, but the '
                'watch has wasp-bootloader: send it '
                'wasp-os-<board>-<version>.zip, or '
                'reloader-<board>-<version>.zip to update the bootloader')
    if kind == 'application' and target == 'infinitime':
        return ('This image is for wasp-bootloader, but the watch runs '
                'InfiniTime: install wasp-bootloader first, with '
                'reloader-mcuboot-<board>-<version>.zip')
    if target == 'dfu':
        return ('This bootloader is neither wasp-bootloader nor InfiniTime: '
                'pass its name or address with -d to send to it anyway')
    return None


def next_address(address):
    """The bootloader advertises at the watch's address plus one."""
    n = int(address.replace(':', ''), 16) + 1
    return ':'.join(f'{(n >> s) & 0xff:02X}' for s in range(40, -1, -8))


def after_reset(address):
    """What to look for once the watch at this address restarts into its
    bootloader: None, any bootloader, on macOS, which hides addresses and
    knows the bootloader by an unrelated one."""
    return address if address and address.count(':') == 5 else None


async def find(target=None, timeout=15.0):
    """Scan for a watch in its bootloader: (device, advertisement).

    Given the address the watch has when running wasp-os, look for that
    address plus one (or the same address, in case the bootloader keeps
    it). Given a name, or an identifier on macOS, look for exactly that.
    Without a target, look for any device offering the DFU service.
    """
    wanted = set()
    if target and target.count(':') == 5:
        wanted = {target.upper(), next_address(target)}
    seen = {}

    def match(d, a):
        seen[d.address] = a
        if wanted:
            return d.address.upper() in wanted
        if target:
            return (ble.matches(d, a, target)
                    and ble.state(d, a) not in (None, 'wasp-os'))
        return DFU_SERVICE in a.service_uuids

    device = await BleakScanner.find_device_by_filter(match, timeout=timeout)
    if device is None:
        raise DfuError(f'Cannot find {target or "a watch"} in its bootloader')
    return device, seen[device.address]


class Updater:
    def __init__(self, address, image, init, progress=None,
                 mode=APPLICATION, sd_size=0, bl_size=0):
        self.mode = mode
        self.sizes = (sd_size, bl_size, len(image) if mode == APPLICATION else 0)
        self.address = address
        self.device = None
        self.target = None      # what the device runs, once found
        self.board = None       # and its board, if its name says
        self.image = image
        self.init = init
        self.progress = progress
        self._client = None
        self._notes = asyncio.Queue()
        self._retries, self._timeout = 1, 10.0

    async def connect(self, retries=3, timeout=10.0):
        """Find the bootloader and connect, retrying on failure.

        Each attempt scans again, since BlueZ forgets a device it failed
        to connect to.
        """
        self._retries, self._timeout = retries, timeout
        for attempt in range(1, retries + 1):
            self.device, adv = await find(self.address, timeout + 5)
            self.target = ble.state(self.device, adv)
            self.board = ble.board_of(self.device, adv)
            self._client = BleakClient(self.device)
            try:
                await self._client.connect(timeout=timeout)
                await self._client.start_notify(
                        CONTROL, lambda c, d: self._notes.put_nowait(bytes(d)))
                return
            except (BleakError, TimeoutError, OSError) as e:
                await self.close()
                if attempt == retries:
                    raise
                log.warning('Connecting to the bootloader failed (%s), '
                            'retrying', e or type(e).__name__)
                await asyncio.sleep(1)

    async def close(self):
        if self._client and self._client.is_connected:
            await self._client.disconnect()

    async def _command(self, *args):
        await self._client.write_gatt_char(CONTROL, bytes(args), response=True)

    async def _data(self, data):
        # Flow control comes from the packet receipts, so no responses
        await self._client.write_gatt_char(PACKET, data, response=False)

    async def _note(self, step, timeout=10.0):
        try:
            return await asyncio.wait_for(self._notes.get(), timeout)
        except TimeoutError:
            raise DfuError(f'The bootloader stopped answering ({step})') from None

    async def _expect(self, procedure, timeout=10.0):
        step = STEPS[procedure]
        note = await self._note(step, timeout)
        # When the image ends on a receipt interval, a last packet receipt
        # may come before the response
        while note[0] == PACKET_RECEIPT:
            note = await self._note(step, timeout)
        if len(note) < 3 or note[0] != RESPONSE or note[1] != procedure:
            raise DfuError(f'Unexpected reply {note.hex()} from the bootloader')
        if note[2] != 1:
            raise DfuError(f'The bootloader reported '
                           f'{RESULTS.get(note[2], note[2])} ({step})')

    async def _start(self):
        """Send START_DFU, connecting again if the write fails.

        A bootloader that has only just started can refuse that first write
        (seen as a GATT "Unlikely Error"); it has taken nothing yet, so try
        again on a fresh connection.
        """
        for attempt in range(1, self._retries + 1):
            try:
                await self._command(START_DFU, self.mode)
                return
            except (BleakError, OSError) as e:
                if (self.target == 'infinitime'
                        and isinstance(e, BleakGATTProtocolError)
                        and e.args[0] == NOT_ALLOWED):
                    raise DfuError(OTA_DISABLED) from e
                if attempt == self._retries:
                    raise
                log.warning('The bootloader refused the update (%s), '
                            'connecting again', e or type(e).__name__)
                await self.close()
                await asyncio.sleep(1)
                await self.connect(self._retries, self._timeout)

    async def run(self):
        image = self.image
        await self._start()
        # The sizes of the SoftDevice, bootloader and application
        await self._data(b''.join(n.to_bytes(4, 'little') for n in self.sizes))
        await self._expect(START_DFU)

        await self._command(INITIALIZE_DFU, 0)
        await self._data(self.init)
        await self._command(INITIALIZE_DFU, 1)
        await self._expect(INITIALIZE_DFU)

        await self._command(PRN_REQUEST, *RECEIPT_INTERVAL.to_bytes(2, 'little'))
        await self._command(RECEIVE_FIRMWARE_IMAGE)

        sent = 0
        for n, i in enumerate(range(0, len(image), PIECE), 1):
            await self._data(image[i:i + PIECE])
            sent = min(i + PIECE, len(image))
            if sent < len(image) and n % RECEIPT_INTERVAL == 0:
                note = await self._note(f'after {sent} of {len(image)} bytes')
                if note[0] == RESPONSE:
                    # The bootloader gave up (or was still busy with an
                    # earlier, interrupted transfer)
                    raise DfuError('The bootloader reported '
                                   f'{RESULTS.get(note[2], note[2])} '
                                   'during the upload')
                if note[0] != PACKET_RECEIPT:
                    raise DfuError(f'Unexpected reply {note.hex()}')
                if self.progress:
                    self.progress(int.from_bytes(note[1:5], 'little'),
                                  len(image))
        if self.progress:
            self.progress(sent, len(image))
        await self._expect(RECEIVE_FIRMWARE_IMAGE, timeout=30)

        await self._command(VALIDATE_FIRMWARE)
        await self._expect(VALIDATE_FIRMWARE, timeout=30)

        # Give the bootloader a moment to finish copying
        await asyncio.sleep(1)
        try:
            await self._command(ACTIVATE_IMAGE_AND_RESET)
        except (BleakError, OSError):
            # It may reset before it acknowledges
            pass
