# SPDX-License-Identifier: LGPL-3.0-or-later
"""ROMFS images of wasp-os apps, put together from a catalogue.

A catalogue (wasp-os-apps-<version>.json, from tools/mkromfs.py catalog)
holds every app and watch face of a build, compiled. An image holds the
ones picked, apps.json with the lists the watch's appregistry takes from
it, and VERSION: the watch mounts only an image for its own firmware.
"""

import base64
import json


def _uint(value):
    # MicroPython's ROMFS varint: 7 bits a byte, most significant first
    out = [value & 0x7f]
    value >>= 7
    while value:
        out.insert(0, 0x80 | (value & 0x7f))
        value >>= 7
    return bytes(out)


def _record(kind, payload):
    return _uint(kind) + _uint(len(payload)) + payload


def image(files):
    """A ROMFS image of files ({name: bytes}), padded to whole words.

    The same bytes as MicroPython's VfsRomWriter (tools/mpremote) makes
    for a flat directory.
    """
    body = b''
    for name in sorted(files):
        n = name.encode('ascii')
        body += _record(5, _uint(len(n)) + n + _record(2, files[name]))
    head = b'\xd2\xcd\x31'
    size = _uint(len(body))
    if (len(head) + len(size) + len(body)) % 2:
        size = b'\x80' + size
    data = head + size + body
    return data + b'\xff' * (-len(data) % 4)


def version_of(data):
    """The firmware version a ROMFS image is for, or None."""
    i = data.rfind(b'VERSION\x02')
    if i < 0:
        return None
    i += 8
    n = 0
    while True:
        n = n << 7 | data[i] & 0x7f
        i += 1
        if not data[i - 1] & 0x80:
            break
    return data[i:i + n].decode()


class CatalogError(Exception):
    pass


def find(catalog, name):
    """The catalogue entry for an app or watch face, by label or module."""
    key = name.replace(' ', '').lower()
    for app in catalog['apps']:
        if key in (app['label'].lower(), app['module'].lower(), app['module'].replace('_', '')):
            return app
    raise CatalogError(f'There is no app or watch face called {name} in the catalogue')


def registry(catalog, apps, face, quick_ring=()):
    """apps.json for these modules: the lists of appregistry.py.

    As tools/configure_wasp_apps.py makes them for a wasp.toml whose apps
    all load at startup. The watch has one watch face, plus those frozen
    into the firmware, so that the Faces app can go back to them.
    """
    entry = {a['module']: a for a in catalog['apps']}
    if entry.get(face, {}).get('kind') != 'face':
        raise CatalogError('Pick a watch face')
    faces = [face] + [a['module'] for a in catalog['apps']
                      if a['kind'] == 'face' and a.get('builtin') and a['module'] != face]

    def path(m):
        return f'apps.user.{m}.{entry[m]["class"]}'

    return {
        'software': [[f'apps.user.{m}', entry[m]['label']] for m in apps if m not in quick_ring],
        'faces': [[f'apps.user.{m}', entry[m]['label']] for m in faces],
        'autoload': ([[path(face), True, False, True]] +
                     [[path(m), m in quick_ring, False, False] for m in apps]),
        'apps': list(apps),
        'watchfaces': [face],
        'quick_ring': [m for m in quick_ring if m in apps],
    }


def closure(catalog, modules):
    """The modules an image of these holds: with what they import, without
    those frozen into the firmware."""
    entry = {a['module']: a for a in catalog['apps']}
    wanted = list(modules)
    for m in wanted:
        for r in entry[m]['requires']:
            if r not in wanted:
                wanted.append(r)
    return [m for m in wanted if not entry[m].get('builtin')]


def build(catalog, apps, face, quick_ring=()):
    """The image for these apps (module names) and this watch face."""
    entry = {a['module']: a for a in catalog['apps']}
    files = {m + '.mpy': base64.b64decode(entry[m]['mpy'])
             for m in closure(catalog, list(apps) + [face])}
    files['apps.json'] = json.dumps(registry(catalog, apps, face, quick_ring)).encode()
    files['VERSION'] = catalog['version'].encode()
    data = image(files)
    if len(data) > catalog['romfs_size']:
        raise CatalogError(f'These take {len(data)} bytes, the watch has room for '
                           f'{catalog["romfs_size"]}: leave some out')
    return data
