# SPDX-License-Identifier: LGPL-3.0-or-later
import base64
import json
import os
import sys

import pytest

from wasptool import romfs

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'micropython',
                                'tools', 'mpremote', 'mpremote'))
from romfs import VfsRomWriter  # noqa: E402


def reference(files):
    """The image MicroPython's own writer makes, padded as tools/mkromfs.py does."""
    rom = VfsRomWriter()
    for name in sorted(files):
        rom.mkfile(name, files[name])
    data = rom.finalise()
    return data + b'\xff' * (-len(data) % 4)


@pytest.mark.parametrize('files', [
    {},
    {'clock.mpy': b'M\x06', 'VERSION': b'0.5'},
    # Lengths of 128 and more take two bytes; an odd total takes padding
    {'snake.mpy': b'x' * 300, 'a.mpy': b'y' * 127, 'VERSION': b'v' * 200},
    {'b.mpy': b'z'},
])
def test_image_matches_micropython(files):
    assert romfs.image(files) == reference(files)


def test_version_of():
    assert romfs.version_of(romfs.image({'VERSION': b'0.5-45-g5a70a76'})) == '0.5-45-g5a70a76'
    assert romfs.version_of(romfs.image({'VERSION': b'v' * 200, 'x.mpy': b'x' * 300})) == 'v' * 200
    assert romfs.version_of(romfs.image({'clock.mpy': b''})) is None


def entry(module, kind='app', requires=(), mpy=b'M'):
    label = ''.join(w.capitalize() for w in module.split('_'))
    return {'module': module, 'class': label + 'App', 'label': label, 'kind': kind,
            'requires': list(requires), 'size': len(mpy),
            'mpy': base64.b64encode(mpy).decode()}


CATALOG = {'version': '0.5', 'romfs_size': 24576, 'apps': [
    entry('snake'), entry('stopwatch'), dict(entry('clock', 'face', mpy=b''), builtin=True),
    entry('week_clock', 'face', ['clock'], b'W'), entry('papier', 'face'),
    entry('big', mpy=b'x' * 30000)]}


def test_registry_like_wasp_toml():
    r = romfs.registry(CATALOG, ['stopwatch', 'snake'], 'week_clock', ['stopwatch'])
    assert r['software'] == [['apps.user.snake', 'Snake']]
    # The face picked, and the one in the firmware to go back to
    assert r['faces'] == [['apps.user.week_clock', 'WeekClock'], ['apps.user.clock', 'Clock']]
    assert r['autoload'] == [['apps.user.week_clock.WeekClockApp', True, False, True],
                             ['apps.user.stopwatch.StopwatchApp', True, False, False],
                             ['apps.user.snake.SnakeApp', False, False, False]]
    assert r['watchfaces'] == ['week_clock']
    assert r['quick_ring'] == ['stopwatch']
    assert romfs.registry(CATALOG, [], 'clock')['faces'] == [['apps.user.clock', 'Clock']]


def files_of(data):
    # Names as they appear in the image, after their length
    return {name for name in ('snake.mpy', 'clock.mpy', 'week_clock.mpy', 'stopwatch.mpy',
                              'papier.mpy', 'apps.json', 'VERSION')
            if bytes([len(name)]) + name.encode() in data}


def test_build_leaves_out_the_builtin_face():
    data = romfs.build(CATALOG, ['snake'], 'week_clock')
    # Week Clock imports Clock, which the firmware has
    assert files_of(data) == {'snake.mpy', 'week_clock.mpy', 'apps.json', 'VERSION'}
    assert romfs.version_of(data) == '0.5'
    assert files_of(romfs.build(CATALOG, [], 'clock')) == {'apps.json', 'VERSION'}


def test_build_needs_one_face_and_room():
    with pytest.raises(romfs.CatalogError, match='watch face'):
        romfs.build(CATALOG, ['snake'], 'snake')
    with pytest.raises(romfs.CatalogError, match='room'):
        romfs.build(CATALOG, ['big'], 'clock')


def test_closure_brings_what_apps_import():
    cat = dict(CATALOG, apps=[dict(a, builtin=False) for a in CATALOG['apps']])
    assert romfs.closure(cat, ['week_clock']) == ['week_clock', 'clock']


def test_find():
    assert romfs.find(CATALOG, 'WeekClock')['module'] == 'week_clock'
    assert romfs.find(CATALOG, 'week_clock')['module'] == 'week_clock'
    assert romfs.find(CATALOG, 'Snake')['module'] == 'snake'
    with pytest.raises(romfs.CatalogError):
        romfs.find(CATALOG, 'tetris')
