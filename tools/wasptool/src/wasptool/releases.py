# SPDX-License-Identifier: LGPL-3.0-or-later
"""The firmware builds published on a website, listed in releases.json."""

import hashlib
import json
import re
import urllib.parse
import urllib.request

from wasptool import __version__

URL = 'https://wasp-os.org/releases.json'
FORMAT = 2
# Format 1 listed the PineTime's files under their old names, directly in
# the release; format 2 lists the files of each board, by role
OLD_NAMES = {'micropython.zip': 'firmware',
             'reloader.zip': 'reloader',
             'reloader-mcuboot.zip': 'reloader-mcuboot',
             'reloader-factory.zip': 'reloader-factory',
             'bootloader-daflasher.zip': 'bootloader-daflasher',
             'bootloader.hex': 'bootloader-hex'}


class ReleaseError(Exception):
    """The releases could not be fetched, or a file is not what it says."""


def _get(url, timeout=30):
    req = urllib.request.Request(
            url, headers={'User-Agent': f'wasptool/{__version__}'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except OSError as e:
        raise ReleaseError(f'cannot fetch {url}: {e}') from None


def fetch(url=URL):
    """The manifest at url, with the url kept to resolve file links."""
    try:
        manifest = json.loads(_get(url))
    except ValueError:
        raise ReleaseError(f'{url} is not a list of releases') from None
    if manifest.get('format') not in (1, FORMAT) or not manifest.get('releases'):
        raise ReleaseError(f'{url} is not a list of releases that this '
                           'wasptool understands: update wasptool')
    if manifest['format'] == 1:
        for r in manifest['releases']:
            files = {OLD_NAMES[n]: dict(name=n, **f)
                     for n, f in r.pop('files').items() if n in OLD_NAMES}
            r['boards'] = {'pinetime': {'files': files}}
        manifest['format'] = FORMAT
    manifest['url'] = url
    return manifest


def parse_version(version):
    """A version from git describe as a tuple to compare, or None.

    "0.4-247-gb3c27a9" is (0, 4, 247): release 0.4 plus 247 commits.
    Builds with uncommitted changes (-dirty) cannot be ordered.
    """
    m = re.fullmatch(r'v?(\d+(?:\.\d+)*)(?:-(\d+)-g[0-9a-f]+)?', version or '')
    if not m:
        return None
    # Padded, so that the commits since 0.5 never outrank 0.5.1
    numbers = tuple(int(n) for n in m[1].split('.'))
    return numbers + (0,) * (3 - len(numbers)) + (int(m[2] or 0),)


def for_board(manifest, board):
    """The releases with a firmware for the board, newest first."""
    return [r for r in manifest['releases']
            if 'firmware' in r['boards'].get(board, {}).get('files', {})]


def latest(manifest, board):
    releases = for_board(manifest, board)
    if not releases:
        raise ReleaseError(f'There are no builds for the {board}')
    return releases[0]


def latest_with(manifest, board, role):
    """The newest release with this file for the board."""
    for r in manifest['releases']:
        if role in r['boards'].get(board, {}).get('files', {}):
            return r
    raise ReleaseError(f'There is no {role} for the {board} in any build')


def newer(manifest, version, board):
    """The releases for the board newer than version, newest first.

    All of them if version cannot be ordered (unknown or a local build).
    """
    current = parse_version(version)
    releases = for_board(manifest, board)
    if current is None:
        return releases
    return [r for r in releases if (parse_version(r['version']) or ()) > current]


def file_of(release, board, role='firmware'):
    """The entry of a release's file for a board: name, url, size, sha256."""
    try:
        return release['boards'][board]['files'][role]
    except KeyError:
        raise ReleaseError(f'{release["version"]} has no {role} for the '
                           f'{board}') from None


def download(manifest, release, board, role='firmware'):
    """A file of a release, as bytes, checked against its sha256."""
    f = file_of(release, board, role)
    url = urllib.parse.urljoin(manifest['url'], f['url'])
    data = _get(url)
    if len(data) != f['size'] or hashlib.sha256(data).hexdigest() != f['sha256']:
        raise ReleaseError(f'{url} does not match its sha256 in releases.json')
    return data
