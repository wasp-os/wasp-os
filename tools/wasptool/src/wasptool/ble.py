# SPDX-License-Identifier: LGPL-3.0-or-later
"""Find a wasp-os watch and talk to its console over Bluetooth.

The console is the Nordic UART Service (NUS): the host writes to one
characteristic and the watch notifies on another. Both the old wasp-os
firmware and upstream MicroPython send and accept at most 20 bytes at a
time, and the watch keeps only 128 received bytes, so anything bigger
than a line needs flow control on top (see :mod:`wasptool.repl`).
"""

import asyncio
import logging

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

NUS_SERVICE = '6e400001-b5a3-f393-e0a9-e50e24dcca9e'
NUS_RX = '6e400002-b5a3-f393-e0a9-e50e24dcca9e'    # host to watch
NUS_TX = '6e400003-b5a3-f393-e0a9-e50e24dcca9e'    # watch to host
CHUNK = 20
# The names the console advertises: the board's, or upstream MicroPython's
# default in builds before December 2026. BlueZ does not always pass on the
# service UUIDs (it can drop them after a connection), so the name is the
# fallback.
NAMES = ('PineTime', 'P8', 'mpus')

# Nordic's legacy DFU service: wasp-bootloader and InfiniTime both offer
# it, under their own names
DFU_SERVICE = '00001530-1212-efde-1523-785feabcd123'
BOOTLOADER_NAMES = ('PineDFU', 'P8DFU', 'K9DFU', 'NitroDFU')
INFINITIME_NAMES = ('InfiniTime',)
# atc1441's bootloader, the step between the stock Da Fit firmware and
# wasp-bootloader; and the stock firmware's own service
ATC_NAMES = ('ATCdfu',)
DAFIT_SERVICE = '0000feea-0000-1000-8000-00805f9b34fb'

# What a watch is running, by what it advertises
STATES = {
    'wasp-os': 'running wasp-os',
    'bootloader': 'wasp-bootloader, waiting for firmware',
    'infinitime': 'InfiniTime',
    'atc': "atc1441's bootloader, on the way from the stock firmware",
    'dafit': 'the stock Da Fit firmware',
    'dfu': 'a bootloader of some kind',
}
ADVICE = {
    'bootloader': 'Send it wasp-os: wasptool update installs the latest '
                  'build, wasptool ota wasp-os-<board>-<version>.zip '
                  'another one',
    'infinitime': 'wasptool update installs wasp-bootloader and then '
                  'wasp-os on it. Charge the watch fully before that: a '
                  'sealed watch that runs out of power while installing '
                  'is hard to recover',
    'atc': 'Send it the SoftDevice and bootloader packages, in this order: '
           'wasptool ota FitBootloaderDFU2.0.1.zip, then wasptool ota '
           'bootloader-daflasher-<board>-<version>.zip, which installs '
           'wasp-bootloader',
    'dafit': "Install atc1441's bootloader first: wasptool dafit "
             'DaFitBootloader23Hacked.bin. Charge the watch fully before '
             'that: a sealed watch that runs out of power while installing '
             'is hard to recover',
    'dfu': 'Not a wasp-os or InfiniTime bootloader: wasptool ota sends to '
           'it only when told its name or address',
}

# The board a watch is, by the name it advertises outside wasp-os
BOARDS = {'PineDFU': 'pinetime', 'P8DFU': 'p8', 'InfiniTime': 'pinetime'}

log = logging.getLogger(__name__)


class NotFound(Exception):
    pass


class Stream:
    """Bytes from the watch, buffered until a reader asks for them."""

    def __init__(self):
        self._buf = bytearray()
        self._more = asyncio.Event()
        self.echo = None
        self.sink = None       # takes the bytes instead of the buffer
        self.connected = True

    def feed(self, data):
        if self.echo:
            self.echo(bytes(data))
        if self.sink:
            self.sink(bytes(data))
        else:
            self._buf += data
        self._more.set()

    async def _wait(self, deadline):
        if not self.connected:
            raise ConnectionError('The watch disconnected')
        timeout = deadline - asyncio.get_running_loop().time()
        if timeout <= 0:
            raise TimeoutError()
        self._more.clear()
        await asyncio.wait_for(self._more.wait(), timeout)

    async def read_until(self, marker, timeout=10.0):
        """Return everything up to marker, and drop the marker itself."""
        deadline = asyncio.get_running_loop().time() + timeout
        while (i := self._buf.find(marker)) < 0:
            try:
                await self._wait(deadline)
            except TimeoutError:
                raise TimeoutError(f'Timed out waiting for {marker!r}, '
                                   f'got {bytes(self._buf[-80:])!r}') from None
        data = bytes(self._buf[:i])
        del self._buf[:i + len(marker)]
        return data

    async def read(self, n, timeout=10.0):
        """Return exactly n bytes."""
        deadline = asyncio.get_running_loop().time() + timeout
        while len(self._buf) < n:
            try:
                await self._wait(deadline)
            except TimeoutError:
                raise TimeoutError(f'Timed out waiting for {n} bytes, got '
                                   f'{len(self._buf)}') from None
        data = bytes(self._buf[:n])
        del self._buf[:n]
        return data

    def pending(self):
        return len(self._buf)

    async def settle(self, quiet=0.3, timeout=3.0):
        """Wait until the watch has stopped sending.

        Hanging up while the watch is still sending output hangs the
        watch: upstream MicroPython's nRF port then waits forever for
        notifications to complete, and the watchdog resets it into the
        bootloader. So let it finish first.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while self.connected and loop.time() < deadline:
            self._more.clear()
            try:
                await asyncio.wait_for(self._more.wait(), quiet)
            except TimeoutError:
                return

    def discard(self):
        self._buf.clear()

    async def write(self, data, response=True):
        raise NotImplementedError


def _is_address(target):
    # A MAC address (Linux, Windows) or a CoreBluetooth UUID (macOS)
    return target.count(':') == 5 or target.count('-') == 4


def state(device, adv):
    """What the watch is running: a key of STATES, or None if this is
    not a watch we know."""
    names = (device.name, adv.local_name)
    if NUS_SERVICE in adv.service_uuids or any(n in NAMES for n in names):
        return 'wasp-os'
    if any(n in BOOTLOADER_NAMES for n in names):
        return 'bootloader'
    if any(n in INFINITIME_NAMES for n in names):
        return 'infinitime'
    if any(n in ATC_NAMES for n in names):
        return 'atc'
    if DFU_SERVICE in adv.service_uuids:
        return 'dfu'
    if DAFIT_SERVICE in adv.service_uuids:
        return 'dafit'
    return None


def board_of(device, adv):
    """The board a watch in a bootloader or running InfiniTime is, or
    None if its name does not say."""
    for name in (device.name, adv.local_name):
        if name in BOARDS:
            return BOARDS[name]
    return None


def matches(device, adv, target=None):
    """True if the advertisement is a wasp-os console we are looking for."""
    if target:
        if _is_address(target):
            return device.address.upper() == target.upper()
        return target in (device.name, adv.local_name)
    return state(device, adv) == 'wasp-os'


async def find(target=None, timeout=10.0):
    """Scan for a watch: by name or address, or else any wasp-os watch."""
    elsewhere = []

    def match(d, a):
        if not matches(d, a, target):
            return False
        if (s := state(d, a)) not in (None, 'wasp-os'):
            # Named, but in a bootloader, say: it has no console
            elsewhere.append(s)
            return False
        return True

    device = await BleakScanner.find_device_by_filter(match, timeout=timeout)
    if device is None:
        if elsewhere:
            raise NotFound(f'{target} is not running wasp-os but '
                           f'{STATES[elsewhere[-1]]}: it has no console')
        what = target or 'a wasp-os watch'
        raise NotFound(f'Cannot find {what}: is it awake, and not '
                       'connected to a phone or another computer?')
    return device


async def scan(timeout=5.0):
    """List the watches in range, as (device, advertisement, state)
    triples: those running wasp-os, and those waiting in a bootloader or
    running InfiniTime, which wasp-os can be installed on."""
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    return [(d, a, s) for d, a in found.values() if (s := state(d, a))]


class Console(Stream):
    """A connection to the console of a watch."""

    def __init__(self, device):
        super().__init__()
        self.device = device
        self._client = BleakClient(device, disconnected_callback=self._lost)
        self.connected = False
        self.on_lost = None

    def _lost(self, client):
        self.connected = False
        self._more.set()
        if self.on_lost:
            self.on_lost()

    @property
    def address(self):
        return self.device.address

    @property
    def name(self):
        return self.device.name

    async def open(self, timeout=10.0):
        await self._client.connect(timeout=timeout)
        self.connected = True
        await self._client.start_notify(NUS_TX, lambda c, d: self.feed(d))

    async def close(self):
        if self._client.is_connected:
            await self.settle()
            await self._client.disconnect()
        self.connected = False

    async def write(self, data, response=True):
        """Write in 20 byte pieces.

        With response, each piece waits until the watch has it, which paces
        the writes. Without, they go out as fast as the link allows: only use
        that when something else stops the watch's buffer overflowing.
        """
        if not self.connected:
            raise ConnectionError('The watch disconnected')
        for i in range(0, len(data), CHUNK):
            await self._client.write_gatt_char(NUS_RX, data[i:i + CHUNK],
                                               response=response)


async def connect(target=None, retries=3, timeout=10.0):
    """Find a watch and connect to its console, retrying on failure.

    The first connection attempt fails now and again, more so on radios
    that share their antenna with Wi-Fi. Each attempt scans again, since
    BlueZ forgets devices it has not seen for a while.
    """
    for attempt in range(1, retries + 1):
        device = await find(target, timeout)
        console = Console(device)
        try:
            log.debug('Connecting to %s (%s)', device.name, device.address)
            await console.open(timeout)
            return console
        except (BleakError, TimeoutError, OSError) as e:
            await console.close()
            if attempt == retries:
                raise ConnectionError(f'Cannot connect to {device.address} '
                                      f'after {retries} attempts: {e}') from e
            log.warning('Connecting failed (%s), retrying', e or type(e).__name__)
            await asyncio.sleep(1)
