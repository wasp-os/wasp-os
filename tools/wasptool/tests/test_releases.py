# SPDX-License-Identifier: LGPL-3.0-or-later

import hashlib
import json

import pytest

from wasptool import releases

FIRMWARE = b'firmware' * 100


def release(version, data=FIRMWARE, boards=('pinetime',)):
    return {
        'version': version, 'date': '2026-11-01', 'commit': 'abc',
        'notes': f'- {version}',
        'boards': {board: {'files': {'firmware': {
            'name': f'wasp-os-{board}-{version}.zip',
            'url': f'releases/{version}/wasp-os-{board}-{version}.zip',
            'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}}}
            for board in boards},
    }


MANIFEST = {'format': 2, 'latest': '0.4-250-gccccccc', 'releases': [
    release('0.4-250-gccccccc', boards=('pinetime', 'p8')),
    release('0.4-247-gbbbbbbb'),
    release('0.4-200-gaaaaaaa'),
]}

# As the site listed its builds before December 2026
OLD_MANIFEST = {'format': 1, 'latest': '0.4-247-gb3c27a9', 'releases': [{
    'version': '0.4-247-gb3c27a9', 'date': '2026-11-01', 'commit': 'b3c',
    'notes': 'first', 'bootloader': '0.3.0-39-g357b9a5',
    'files': {'micropython.zip': {
        'url': 'releases/0.4-247-gb3c27a9/micropython.zip',
        'size': len(FIRMWARE), 'sha256': hashlib.sha256(FIRMWARE).hexdigest()}},
}]}


@pytest.fixture
def server(monkeypatch):
    """Serve MANIFEST and its files; returns the URLs fetched."""
    files = {'https://example.org/wasp/releases.json': json.dumps(MANIFEST).encode()}
    for r in MANIFEST['releases']:
        for board in r['boards'].values():
            files['https://example.org/wasp/' + board['files']['firmware']['url']] = FIRMWARE
    fetched = []

    def get(url, timeout=30):
        fetched.append(url)
        if url not in files:
            raise releases.ReleaseError(f'cannot fetch {url}: 404')
        return files[url]
    monkeypatch.setattr(releases, '_get', get)
    return files, fetched


@pytest.mark.parametrize('version, parsed', (
    ('0.4-247-gb3c27a9', (0, 4, 0, 247)),
    ('v0.4', (0, 4, 0, 0)),
    ('0.4.1-3-g1234567', (0, 4, 1, 3)),
    ('0.4-245-gf34b6c5-dirty', None),
    ('b3c27a9', None),
    (None, None),
))
def test_parse_version(version, parsed):
    assert releases.parse_version(version) == parsed


def test_patch_release_outranks_commits():
    assert releases.parse_version('0.5.1') > releases.parse_version('0.5-3-gabcdef0')


def test_newer():
    names = lambda rs: [r['version'] for r in rs]
    assert names(releases.newer(MANIFEST, '0.4-247-gbbbbbbb', 'pinetime')) == ['0.4-250-gccccccc']
    assert names(releases.newer(MANIFEST, '0.4-250-gccccccc', 'pinetime')) == []
    assert names(releases.newer(MANIFEST, '0.4-300-gddddddd', 'pinetime')) == []
    # Older than all, unknown, or a local build: everything is news
    assert len(releases.newer(MANIFEST, '0.3', 'pinetime')) == 3
    assert len(releases.newer(MANIFEST, None, 'pinetime')) == 3
    assert len(releases.newer(MANIFEST, '0.4-249-gf34b6c5-dirty', 'pinetime')) == 3
    # Only the builds for the board count
    assert names(releases.newer(MANIFEST, None, 'p8')) == ['0.4-250-gccccccc']
    assert releases.newer(MANIFEST, None, 'p8b') == []
    with pytest.raises(releases.ReleaseError, match='no builds for the p8b'):
        releases.latest(MANIFEST, 'p8b')


def test_fetch_and_download(server):
    files, fetched = server
    m = releases.fetch('https://example.org/wasp/releases.json')
    assert releases.latest(m, 'pinetime')['version'] == '0.4-250-gccccccc'
    assert releases.download(m, releases.latest(m, 'p8'), 'p8') == FIRMWARE
    # File links are relative to releases.json
    assert fetched[-1] == ('https://example.org/wasp/releases/'
                           '0.4-250-gccccccc/wasp-os-p8-0.4-250-gccccccc.zip')
    assert releases.file_of(releases.latest(m, 'p8'), 'p8')['name'] == \
        'wasp-os-p8-0.4-250-gccccccc.zip'


def test_fetch_old_format(monkeypatch):
    monkeypatch.setattr(releases, '_get', lambda url, timeout=30: json.dumps(OLD_MANIFEST).encode())
    m = releases.fetch('https://example.org/wasp/releases.json')
    assert m['format'] == 2
    f = releases.file_of(releases.latest(m, 'pinetime'), 'pinetime')
    assert f['name'] == 'micropython.zip'
    assert f['url'] == 'releases/0.4-247-gb3c27a9/micropython.zip'
    assert releases.newer(m, None, 'p8') == []


def test_download_checks_sha256(server):
    files, _ = server
    m = releases.fetch('https://example.org/wasp/releases.json')
    files['https://example.org/wasp/releases/0.4-250-gccccccc/'
          'wasp-os-pinetime-0.4-250-gccccccc.zip'] = b'tampered' * 100
    with pytest.raises(releases.ReleaseError, match='sha256'):
        releases.download(m, releases.latest(m, 'pinetime'), 'pinetime')


@pytest.mark.parametrize('body', (b'<html>', b'{"format": 3, "releases": [1]}',
                                  b'{"format": 2, "releases": []}'))
def test_fetch_rejects(monkeypatch, body):
    monkeypatch.setattr(releases, '_get', lambda url, timeout=30: body)
    with pytest.raises(releases.ReleaseError):
        releases.fetch('https://example.org/releases.json')


def test_latest_with():
    import copy
    manifest = copy.deepcopy(MANIFEST)
    manifest['releases'][1]['boards']['pinetime']['files']['reloader'] = {}
    assert releases.latest_with(manifest, 'pinetime', 'reloader')['version'] == '0.4-247-gbbbbbbb'
    with pytest.raises(releases.ReleaseError):
        releases.latest_with(manifest, 'p8', 'reloader')
