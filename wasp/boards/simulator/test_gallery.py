# SPDX-License-Identifier: LGPL-3.0-or-later
"""The gallery app, with real BMP files in a temporary gallery/."""

import os
import shutil
import struct

import pytest
import wasp
from apps.gallery import GalleryApp

MASKS = struct.pack('<III', 0xf800, 0x07e0, 0x001f)


def bmp(width, height, pixel, top_down=False):
    """An RGB565 BMP (V5 header) where pixel(x, y) gives each colour."""
    stride = (2 * width + 3) & ~3
    rows = []
    for y in range(height):
        row = b''.join(struct.pack('<H', pixel(x, y)) for x in range(width))
        rows.append(row.ljust(stride, b'\0'))
    if not top_down:
        rows.reverse()
    data = b''.join(rows)
    dib = struct.pack('<IiiHHIIiiII', 124, width, -height if top_down else height,
                      1, 16, 3, len(data), 2835, 2835, 0, 0)
    dib += MASKS + bytes(124 - len(dib) - len(MASKS))
    offset = 14 + len(dib)
    return struct.pack('<2sIHHI', b'BM', offset + len(data), 0, 0, offset) + dib + data


@pytest.fixture
def gallery(monkeypatch):
    """The app, its gallery/ and the rows it writes to the display."""
    os.makedirs('gallery')
    display = wasp.watch.display
    rows = []
    monkeypatch.setattr(display, 'write_data', lambda buf: rows.append(bytes(buf)))
    app = GalleryApp()
    yield app, rows
    shutil.rmtree('gallery')


def put(name, data):
    with open('gallery/' + name, 'wb') as f:
        f.write(data)


def swipe(app, direction=wasp.EventType.LEFT):
    app.swipe((direction, 120, 120))


def test_empty_swipe(gallery):
    app, rows = gallery
    app.foreground()
    rows.clear()
    swipe(app)
    swipe(app, wasp.EventType.RIGHT)
    assert app.index == 0
    assert rows == []


@pytest.mark.parametrize('top_down', [False, True])
def test_odd_width(gallery, top_down):
    """Rows are padded to 4 bytes; each row must still start in place."""
    app, rows = gallery
    put('odd', bmp(3, 4, lambda x, y: y * 16 + x, top_down))
    app.foreground()
    image = rows[-4:]
    for y, row in enumerate(image):
        # Sent to the display big endian
        assert row == b''.join(struct.pack('>H', y * 16 + x) for x in range(3))


def test_truncated(gallery, monkeypatch):
    app, rows = gallery
    shown = []
    monkeypatch.setattr(app, '_invalid_file', shown.append)
    put('short', bmp(10, 10, lambda x, y: 0xffff)[:-30])
    app.foreground()
    assert shown == ['short']


def test_directory(gallery, monkeypatch):
    app, rows = gallery
    shown = []
    monkeypatch.setattr(app, '_invalid_file', shown.append)
    os.makedirs('gallery/holiday')
    app.foreground()
    swipe(app)
    assert shown == ['holiday', 'holiday']
