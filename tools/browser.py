#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Build the browser simulator: a static site that runs wasp-os in a page.

The Python files are laid out as they are on the watch, with the browser
board's machine.py, watch.py and main.py at the top, and listed in
files.json for the page to load.
"""

import argparse
import json
import pathlib
import shutil

ROOT = pathlib.Path(__file__).resolve().parent.parent
WASP = ROOT / 'wasp'
BOARD = WASP / 'boards' / 'browser'

# Not for the browser: other boards, C modules, and the watch's own start-up
SKIP_DIRS = {'boards', 'modules', '__pycache__'}
SKIP_FILES = {'main.py', 'boot.py', 'shell.py'}


def python_files():
    """{path on the watch: source path}"""
    files = {}
    for path in sorted(WASP.rglob('*.py')):
        rel = path.relative_to(WASP)
        if SKIP_DIRS.intersection(rel.parts[:-1]) or \
                (len(rel.parts) == 1 and rel.name in SKIP_FILES):
            continue
        files[rel.as_posix()] = path
    for path in sorted(BOARD.glob('*.py')):
        files[path.name] = path
    return files


def build(out, micropython=None):
    if out.exists():
        shutil.rmtree(out)
    files = python_files()
    for rel, path in files.items():
        dest = out / 'wasp' / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    (out / 'files.json').write_text(json.dumps(sorted(files)) + '\n')
    for name in ('index.html', 'wasp.mjs'):
        shutil.copyfile(BOARD / name, out / name)
    shutil.copyfile(ROOT / 'res' / 'simulator_skin.png', out / 'skin.png')
    if micropython:
        (out / 'micropython').mkdir()
        for name in ('micropython.mjs', 'micropython.wasm'):
            shutil.copyfile(micropython / name, out / 'micropython' / name)
    print(f'Built {len(files)} Python files into {out}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', type=pathlib.Path,
                        default=ROOT / 'build-browser',
                        help='where to build it (default: build-browser)')
    parser.add_argument('--micropython', type=pathlib.Path, metavar='DIR',
                        help='serve MicroPython from the site: a directory '
                             'with micropython.mjs and micropython.wasm '
                             '(default: load it from the npm CDN)')
    args = parser.parse_args()
    build(args.out, args.micropython)


if __name__ == '__main__':
    main()
