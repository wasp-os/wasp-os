#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Build the browser simulator: a static site that runs wasp-os in a page.

The Python files are laid out as they are on the watch, with the browser
board's machine.py, watch.py and main.py at the top, and listed in
files.json for the page to load. Unlike the watches, it has every app and
watch face in apps/ and watch_faces/, and every app starts enabled; the
quick ring and the default watch face are wasp.toml's.
"""

import argparse
import json
import pathlib
import shutil
import sys
import tomllib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import configure_wasp_apps  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
WASP = ROOT / 'wasp'
BOARD = WASP / 'boards' / 'browser'

# Not for the browser: other boards, C modules, and the watch's own start-up
SKIP_DIRS = {'boards', 'modules', '__pycache__'}
SKIP_FILES = {'main.py', 'boot.py', 'shell.py'}

# Apps that refuse to start without a file of their own on /flash
NEEDS_A_FILE = {'apps/haiku.py'}


def all_apps():
    """wasp.toml, with every other app and watch face added and enabled."""
    with open(ROOT / 'wasp.toml', 'rb') as f:
        config = tomllib.load(f)
    for key, folder in (('app', 'apps'), ('watchface', 'watch_faces')):
        listed = {entry['file'] for entry in config[key]}
        for path in sorted((ROOT / folder).glob('*.py')):
            rel = f'{folder}/{path.name}'
            if rel not in listed:
                config[key].append({'file': rel})
    for app in config['app']:
        if app['file'] not in NEEDS_A_FILE:
            app.setdefault('auto_load', True)
    return config


def python_files(config):
    """{path on the watch: source path}"""
    files = {}
    for path in sorted(WASP.rglob('*.py')):
        rel = path.relative_to(WASP)
        if SKIP_DIRS.intersection(rel.parts[:-1]) or \
                (len(rel.parts) == 1 and rel.name in SKIP_FILES) or \
                rel.parts[:2] == ('apps', 'user') or \
                rel.as_posix() == 'appregistry.py':
            continue
        files[rel.as_posix()] = path
    for entry in config['app'] + config['watchface']:
        files['apps/user/' + entry['file'].split('/')[-1]] = ROOT / entry['file']
    for path in sorted(BOARD.glob('*.py')):
        files[path.name] = path
    return files


def build(out, micropython=None):
    if out.exists():
        shutil.rmtree(out)
    config = all_apps()
    files = python_files(config)
    for rel, path in files.items():
        dest = out / 'wasp' / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    files['appregistry.py'] = None
    (out / 'wasp' / 'appregistry.py').write_text(
        configure_wasp_apps.registry(config))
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
