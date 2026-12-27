# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""The NOR flash driver under real LittleFS, in MicroPython's unix port:
CPython has no LittleFS. The chip is a fake one in RAM."""

import os
import subprocess

import pytest

from paths import ROOT

MICROPYTHON = os.path.join(ROOT, 'micropython/ports/unix/build-standard/micropython')

CHIP = r'''
import vfs
from nor_flash import NORFlash

class Chip:
    """Just enough of a 256 KiB SPI NOR flash."""
    def __init__(self):
        self.mem = bytearray(b'\xff' * (1 << 18))
        self.cmd = None
        self.addr = 0
        self.wel = False
    def cs(self, level):
        if level:
            self.cmd = None
    def write(self, buf):
        if self.cmd is None:
            self.cmd = buf[0]
            if self.cmd == 0x06:
                self.wel = True
            if len(buf) >= 4:
                self.addr = buf[1] << 16 | buf[2] << 8 | buf[3]
                if self.cmd == 0x20 and self.wel:
                    a = self.addr & ~0xfff
                    self.mem[a:a + 4096] = b'\xff' * 4096
                    self.wel = False
        elif self.cmd == 0x02 and self.wel:
            for i, b in enumerate(buf):
                self.mem[self.addr + i] &= b
            self.wel = False
    def readinto(self, buf):
        if self.cmd == 0x03:
            buf[:] = self.mem[self.addr:self.addr + len(buf)]
            self.addr += len(buf)
    def write_readinto(self, out, into):
        cmd = out[0]
        self.cmd = cmd
        if cmd == 0x9f:
            into[1:4] = b'\xef\x40\x12'
        elif cmd == 0x05:
            into[1] = 0

chip = Chip()
flash = NORFlash(chip, chip.cs)
vfs.VfsLfs2.mkfs(flash)
'''

SCRIPT = CHIP + r'''
vfs.mount(vfs.VfsLfs2(flash), '/fs')
import os
os.mkdir('/fs/d')

def boom(*a):
    del flash._program
    del flash._erase
    raise MemoryError('injected')
flash._program = boom
flash._erase = boom
try:
    os.rmdir('/fs/d')
except Exception:
    pass

# Before the fix the MemoryError left LittleFS pointing into its stack,
# and this write looped forever
with open('/fs/f', 'w') as f:
    f.write('x')
os.rmdir('/fs/d')
print(sorted(os.listdir('/fs')), os.statvfs('/fs')[3] > 0)
'''


@pytest.mark.skipif(not os.path.exists(MICROPYTHON),
                    reason='needs the unix port: make -C micropython/ports/unix')
def test_an_error_mid_write_leaves_littlefs_working():
    assert run(SCRIPT) == ["['f']", 'True']


# Mounted as the watches mount it (see mount_flash in watch.py.in), with
# the watchdog's alive() counted
ALIVE = CHIP + r'''
calls = []
flash.alive = lambda: calls.append(1)
vfs.mount(vfs.VfsLfs2(flash, lookahead=128), '/fs')
with open('/fs/f', 'w') as f:
    f.write('x' * 5000)
written = len(calls)
with open('/fs/f') as f:
    print(len(f.read()), written > 0, len(calls) > written)
'''


@pytest.mark.skipif(not os.path.exists(MICROPYTHON),
                    reason='needs the unix port: make -C micropython/ports/unix')
def test_every_block_tells_the_watchdog_it_is_alive():
    assert run(ALIVE) == ['5000', 'True', 'True']


def run(script):
    env = dict(os.environ, MICROPYPATH=os.path.join(ROOT, 'wasp/drivers'))
    out = subprocess.run([MICROPYTHON, '-X', 'heapsize=4M', '-c', script], env=env, capture_output=True,
                         text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    return out.stdout.split()
