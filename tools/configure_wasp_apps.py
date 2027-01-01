#!/usr/bin/env python3
"""Configure the wasp distribution based on the provided wasp.toml config

    This script generates the following files and directories
        wasp/apps/user/
        wasp/boards/manifest_user_apps.py
        wasp/appregistry.py
        wasp/apps/user/apps.json
        wasp/boards/simulator/appregistry.py

    The firmware and its ROMFS image get the apps and watch faces wasp.toml
    picks. The simulator gets all of them, as the browser simulator does
    (see all_apps), so that every app can be tried and tested.
"""

import json
import tomllib
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Apps that refuse to start without a file of their own on /flash
NEEDS_A_FILE = {'apps/haiku.py'}


def _snake_case_to_pascal_case(s):
    out = ''
    for word in s.split('_'):
        out = out + word[:1].upper() + word[1:]
    return out


def _file_path_to_class_name(path):
    return _snake_case_to_pascal_case(path.split('/')[-1].split('.')[0]) + 'App'


def _file_path_to_display_name(path):
    return _snake_case_to_pascal_case(path.split('/')[-1].split('.')[0])


def _module(path):
    return 'apps.user.' + path.split('/')[-1].split('.')[0]


def registry_data(config):
    """What the system loads, from the config: the lists of appregistry.py.

    Also the module names of what was picked ('apps', 'watchfaces' and
    'quick_ring'), for tools that change the selection later.
    """
    apps = config.get('app', [])
    faces = config.get('watchface', [])

    # The first to autoload is the default watch face: the last one marked
    # default, else the first
    defaults = [f for f in faces if f.get('default')] or faces[:1]
    default = defaults[-1] if defaults else None
    autoload = []
    if default:
        autoload.append((_module(default['file']) + '.' + _file_path_to_class_name(default['file']),
                         True, False, True))
    # Then the quick ring and auto_load apps, in the order of the config
    for app in apps:
        if app.get('quick_ring') or app.get('auto_load'):
            autoload.append((_module(app['file']) + '.' + _file_path_to_class_name(app['file']),
                             bool(app.get('quick_ring')), False, bool(app.get('no_except'))))
    short = lambda entry: entry['file'].split('/')[-1].split('.')[0]  # noqa: E731
    return {
        # In the Software app
        'software': [(_module(a['file']), _file_path_to_display_name(a['file']))
                     for a in apps if not a.get('quick_ring')],
        # In the Faces app
        'faces': [(_module(f['file']), _file_path_to_display_name(f['file'])) for f in faces],
        'autoload': autoload,
        'apps': [short(a) for a in apps],
        # The default first: tools take that one as the watch face
        'watchfaces': [short(f) for f in defaults[-1:] + [f for f in faces if f is not default]],
        'quick_ring': [short(a) for a in apps if a.get('quick_ring')],
    }


# A ROMFS image with its own apps brings their lists: see tools/mkromfs.py
ROMFS_OVERRIDE = """
try:
    import json
    with open('/rom/apps.json') as _f:
        _r = json.load(_f)
    software_list = tuple(tuple(a) for a in _r['software'])
    faces_list = tuple(tuple(a) for a in _r['faces'])
    autoload_list = tuple(tuple(a) for a in _r['autoload'])
    del _f, _r
except (OSError, ValueError, KeyError):
    pass
"""


def registry(config):
    """The text of wasp/appregistry.py for the config."""
    data = registry_data(config)
    out = ['# This file is auto generated from the wasp.toml. Manual changes will be overwritten. \n\n']
    for name in ('software', 'faces', 'autoload'):
        out.append(f'{name}_list = (\n')
        for entry in data[name]:
            out.append(f'    {tuple(entry)!r},\n')
        out.append(')\n\n')
    out.append(ROMFS_OVERRIDE)
    return ''.join(out)


def all_apps(config, enable=True):
    """The config, with every other app and watch face added; with enable,
    every app starts enabled. The quick ring and the default watch face
    stay as the config has them."""
    config = {key: [dict(entry) for entry in value] for key, value in config.items()}
    for key, folder in (('app', 'apps'), ('watchface', 'watch_faces')):
        listed = {entry['file'] for entry in config.get(key, [])}
        for path in sorted((ROOT / folder).glob('*.py')):
            rel = f'{folder}/{path.name}'
            if rel not in listed:
                config.setdefault(key, []).append({'file': rel})
    if enable:
        for app in config['app']:
            if app['file'] not in NEEDS_A_FILE:
                app.setdefault('auto_load', True)
    return config


def main(path):
    with open(path, 'rb') as config_file:
        config = tomllib.load(config_file)

    # Copy every app and watch face to the wasp app user directory: the
    # simulator has them all, the firmware freezes what the manifest lists
    every = all_apps(config, enable=False)
    for app in every.get('app') + every.get('watchface'):
        os.system('cp ' + app.get('file') + ' wasp/apps/user/' + app.get('file').split('/')[-1])

    # Create the user app manifest containing all user apps and watch faces
    with open('wasp/boards/manifest_user_apps.py', 'w') as manifest_file:
        manifest_file.write('# This file is auto generated from the wasp.toml. Manual changes will be overwritten. \n\n')
        manifest_file.write('manifest = (\n')
        for app in config.get('app') + config.get('watchface'):
            manifest_file.write('    \'' + 'apps/user/' + app.get('file').split('/')[-1] + '\',\n')
        manifest_file.write(')')

    # Create a registry for the os to use to populate its lists, and the
    # same as data for the ROMFS image (see tools/mkromfs.py)
    with open('wasp/appregistry.py', 'w') as reg_file:
        reg_file.write(registry(config))
    with open('wasp/apps/user/apps.json', 'w') as f:
        json.dump(registry_data(config), f)
    # The simulator's, which comes first on its path: every app and watch
    # face can be picked, those wasp.toml enables start enabled
    with open('wasp/boards/simulator/appregistry.py', 'w') as reg_file:
        reg_file.write(registry(every))


if __name__ == '__main__':
    main(sys.argv[1])
