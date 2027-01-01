#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen
"""Build ROMFS images of wasp-os apps, and the catalogue of all of them.

The watch mounts its ROMFS at /rom and puts it on sys.path, where
Manager.register finds an app that is not frozen. An image holds:

* the apps, compiled with mpy-cross as frozen ones would be, at the top
  level (clock.mpy, snake.mpy, ...);
* apps.json, the lists appregistry.py takes over from the frozen ones
  (see tools/configure_wasp_apps.py);
* VERSION, the firmware the image was built for: the watch mounts no other
  (see wasp/boards/nrf52832/romfs.py).

``image`` builds the image for the apps wasp.toml picks; with --hex it is
merged into the firmware's Intel hex file at its flash address, so that the
firmware package installs both. ``catalog`` compiles every app and watch
face into one JSON file, from which wasptool and the companion site put an
image together for the apps a user picks.

Modules named with --builtin are frozen into the firmware (the Clock watch
face, so that a watch always has one): images leave them out, and the
catalogue lists them without code.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'micropython',
                                'tools', 'mpremote', 'mpremote'))
from romfs import VfsRomWriter  # noqa: E402


def compile_mpy(src, mpy_cross):
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'out.mpy')
        subprocess.run([mpy_cross, '-march=armv7m', '-O3',
                        '-s', os.path.basename(src), '-o', out, src], check=True)
        with open(out, 'rb') as f:
            return f.read()


def make_image(files, version):
    """An image of files ({name: bytes}) and VERSION, padded to whole words."""
    rom = VfsRomWriter()
    for name in sorted(files):
        rom.mkfile(name, files[name])
    rom.mkfile('VERSION', version.encode())
    image = rom.finalise()
    return image + b'\xff' * (-len(image) % 4)


def pascal(name):
    return ''.join(word[:1].upper() + word[1:] for word in name.split('_'))


def requires(src):
    """The other apps an app imports, as apps.user.name when frozen."""
    with open(src) as f:
        return sorted(set(re.findall(r'\bapps\.user\.(\w+)', f.read())))


def check_size(image, size):
    if len(image) > size:
        sys.exit(f'ROMFS image is {len(image)} bytes, the region only {size}: '
                 'take apps out of wasp.toml')


def module_of(src):
    return os.path.basename(src)[:-3]


def cmd_image(args):
    sources = [s for s in args.sources if module_of(s) not in args.builtin]
    files = {module_of(src) + '.mpy': compile_mpy(src, args.mpy_cross) for src in sources}
    if args.registry:
        with open(args.registry, 'rb') as f:
            files['apps.json'] = f.read()
    image = make_image(files, args.version)
    check_size(image, args.size)
    with open(args.output, 'wb') as f:
        f.write(image)
    if args.hex:
        import intelhex
        ih = intelhex.IntelHex(args.firmware)
        if ih.maxaddr() >= args.start:
            sys.exit('The firmware reaches into the ROMFS region')
        rom = intelhex.IntelHex()
        rom.frombytes(image, offset=args.start)
        ih.merge(rom)
        ih.write_hex_file(args.hex)
    print(f'ROMFS: {len(sources)} apps, {len(image)} of {args.size} bytes')


def cmd_catalog(args):
    apps = []
    for src in sorted(args.sources):
        module = module_of(src)
        builtin = module in args.builtin
        mpy = b'' if builtin else compile_mpy(src, args.mpy_cross)
        apps.append({
            'module': module,
            'class': pascal(module) + 'App',
            'label': pascal(module),
            'kind': 'face' if os.path.basename(os.path.dirname(src)) == 'watch_faces' else 'app',
            'requires': [r for r in requires(src) if r != module],
            'size': len(mpy),
            'mpy': base64.b64encode(mpy).decode(),
            'builtin': builtin,
        })
    catalog = {'version': args.version, 'romfs_size': args.size, 'apps': apps}
    with open(args.output, 'w') as f:
        json.dump(catalog, f, separators=(',', ':'))
    print(f'Catalogue: {len(apps)} apps and watch faces, {os.path.getsize(args.output)} bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    for name, func in (('image', cmd_image), ('catalog', cmd_catalog)):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument('--mpy-cross', required=True)
        p.add_argument('--version', required=True)
        p.add_argument('--size', type=lambda s: int(s, 0), required=True,
                       help='size of the ROMFS region in flash')
        p.add_argument('-o', '--output', required=True)
        p.add_argument('--builtin', action='append', default=[], metavar='MODULE',
                       help='a module frozen into the firmware, left out of images')
        p.add_argument('sources', nargs='+')
        if name == 'image':
            p.add_argument('--registry', help="apps.json, from configure_wasp_apps.py")
            p.add_argument('--start', type=lambda s: int(s, 0),
                           help='flash address of the region, for --hex')
            p.add_argument('--firmware', help='the firmware as Intel hex, for --hex')
            p.add_argument('--hex', help='write the firmware with the image as Intel hex')
    args = parser.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
