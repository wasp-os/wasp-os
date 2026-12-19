# SPDX-License-Identifier: LGPL-3.0-or-later
"""Images for the gallery app: RGB565 BMP files that fit its screen."""

import os
import re
import struct

SIZE = 240
MASKS = struct.pack('<III', 0xf800, 0x07e0, 0x001f)


class ImageError(Exception):
    """The image cannot go in the gallery."""


def bmp(width, height, rgb):
    """An RGB565 BMP with a V5 header, from RGB bytes listed from the top row."""
    stride = (2 * width + 3) & ~3
    data = bytearray(stride * height)
    for y in range(height):
        # BMP rows go from the bottom up
        out = (height - 1 - y) * stride
        for i in range(3 * width * y, 3 * width * (y + 1), 3):
            r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
            struct.pack_into('<H', data, out, (r >> 3) << 11 | (g >> 2) << 5 | b >> 3)
            out += 2
    dib = struct.pack('<IiiHHIIiiII', 124, width, height, 1, 16, 3, len(data),
                      2835, 2835, 0, 0) + MASKS
    dib += bytes(124 - len(dib))
    offset = 14 + len(dib)
    return struct.pack('<2sIHHI', b'BM', offset + len(data), 0, 0, offset) + dib + data


def is_gallery_bmp(data):
    """Whether the gallery app can show this file as it is."""
    if len(data) < 0x42 or data[:2] != b'BM':
        return False
    offset, dib, width, height, _, bits, compression = struct.unpack_from('<IIiiHHI', data, 10)
    height = abs(height)
    return (dib == 124 and bits == 16 and compression == 3
            and data[0x36:0x42] == MASKS and 0 < width <= SIZE and height <= SIZE
            and len(data) >= offset + ((2 * width + 3) & ~3) * height)


def convert(path, fit=False):
    """The image at path as a 240x240 BMP: cropped to fill the screen, or
    scaled to fit on it with black bars."""
    with open(path, 'rb') as f:
        data = f.read()
    if is_gallery_bmp(data):
        return data
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise ImageError('converting images needs Pillow: '
                         "pip install 'wasptool[images]'") from None
    try:
        img = Image.open(path)
        img = ImageOps.exif_transpose(img).convert('RGB')
    except OSError as e:
        raise ImageError(f'{path}: {e}') from None
    if fit:
        img = ImageOps.pad(img, (SIZE, SIZE), Image.LANCZOS, color='black')
    else:
        img = ImageOps.fit(img, (SIZE, SIZE), Image.LANCZOS)
    return bmp(SIZE, SIZE, img.tobytes())


def name_for(path):
    """A name for the image on the watch, from its file name."""
    stem = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r'[^A-Za-z0-9_-]+', '_', stem).strip('_')[:24] or 'image'
