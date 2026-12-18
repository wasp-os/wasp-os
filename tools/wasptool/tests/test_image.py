# SPDX-License-Identifier: LGPL-3.0-or-later

import asyncio
import os
import struct

import pytest
from PIL import Image

from fake_watch import FakeWatch
from test_repl import session
from wasptool import image, watch


def pixel(data, x, y):
    """The RGB565 value at x, y of a bottom-up BMP."""
    offset, width, height = (struct.unpack_from('<I', data, 10)[0],
                             *struct.unpack_from('<ii', data, 18))
    stride = (2 * width + 3) & ~3
    return struct.unpack_from('<H', data, offset + (height - 1 - y) * stride + 2 * x)[0]


def test_bmp_odd_width():
    rgb = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255]) * 2     # 3x2: red, green, blue
    data = image.bmp(3, 2, rgb)
    assert image.is_gallery_bmp(data)
    assert [pixel(data, x, 1) for x in range(3)] == [0xf800, 0x07e0, 0x001f]
    assert len(data) == 138 + 8 * 2


def test_not_gallery_bmp():
    good = image.bmp(4, 4, bytes(48))
    assert not image.is_gallery_bmp(good[:-1])
    assert not image.is_gallery_bmp(b'BM' + bytes(100))
    assert not image.is_gallery_bmp(image.bmp(241, 1, bytes(3 * 241)))


@pytest.mark.parametrize('fit, corner', ((False, 0xf800), (True, 0)))
def test_convert(tmp_path, fit, corner):
    # Red, wider than the screen: cropped it fills it, fitted it has black bars
    path = tmp_path / 'wide.png'
    Image.new('RGB', (480, 120), 'red').save(path)
    data = image.convert(path, fit=fit)
    assert struct.unpack_from('<ii', data, 18) == (240, 240)
    assert pixel(data, 0, 0) == corner
    assert pixel(data, 120, 120) == 0xf800


def test_convert_keeps_gallery_bmp(tmp_path):
    data = image.bmp(10, 20, bytes(600))
    path = tmp_path / 'ready.bmp'
    path.write_bytes(data)
    assert image.convert(path) == data


def test_convert_bad_file(tmp_path):
    path = tmp_path / 'notes.txt'
    path.write_text('not an image')
    with pytest.raises(image.ImageError):
        image.convert(path)


@pytest.mark.parametrize('path, name', (
    ('/tmp/Holiday photo (2).JPG', 'Holiday_photo_2'),
    ('x/' + 'a' * 40 + '.png', 'a' * 24),
    ('((.jpg', 'image'),
))
def test_name_for(path, name):
    assert image.name_for(path) == name


def test_add_remove(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, 'statvfs', lambda p: (4096, 0, 0, 0, 1000), raising=False)
    data = image.bmp(2, 2, bytes(12))

    async def go():
        repl = await session(FakeWatch())
        assert await watch.images(repl) == []
        await watch.add_image(repl, data, 'cat')
        assert (tmp_path / 'gallery' / 'cat').read_bytes() == data
        assert not (tmp_path / 'gallery.part').exists()
        assert await watch.images(repl) == ['cat']
        await watch.remove_image(repl, 'cat')
        assert await watch.images(repl) == []
    asyncio.run(go())


def test_add_too_big(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, 'statvfs', lambda p: (4096, 0, 0, 0, 20), raising=False)

    async def go():
        repl = await session(FakeWatch())
        with pytest.raises(watch.NotAvailable):
            await watch.add_image(repl, bytes(100_000), 'big')
    asyncio.run(go())
    assert not (tmp_path / 'gallery.part').exists()
