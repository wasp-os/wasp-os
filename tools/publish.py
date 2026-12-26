#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Publish a build of wasp-os to the website.

Builds the firmware, copies it into a release folder of the site, adds
the release to releases.json and writes the landing page again. With
--upload, it first fetches releases.json from the server, so that the
releases published before are kept, then copies the site there.

    tools/publish.py --upload zerosum.x14.nl:/srv/wasp-os/www

The site is kept in build-site/; files on the server that are not there
are left alone, so old releases stay online.
"""

import argparse
import datetime
import glob
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import news  # noqa: E402

# Where this script and the site's pages are, and the wasp-os tree whose
# builds are published: the same, unless --tree says otherwise
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TREE = ROOT
SITE_URL = 'https://wasp-os.org/'
SOURCE_URL = 'https://github.com/wasp-os/wasp-os'
DOCS_URL = 'https://docs.wasp-os.org/'

# What each file is for, in the order the builds page lists them: its role
# in releases.json, how the Makefile names it in build-<board>/ (with the
# board and version since December 2026) and what it is for. Only the
# firmware is required: the bootloader files change rarely and need the
# ARM toolchain to build.
FILES = (
    ('firmware', 'wasp-os-{board}-*.zip',
     'Update the firmware of a watch that runs wasp-os (wasptool ota)'),
    ('reloader', 'reloader-{board}-*.zip',
     'Update the bootloader of a watch that has the wasp-os bootloader'),
    ('reloader-mcuboot', 'reloader-mcuboot-{board}-*.zip',
     'Install the wasp-os bootloader on a watch that runs InfiniTime'),
    ('reloader-factory', 'reloader-factory-{board}-*.zip',
     'Install the wasp-os bootloader on a watch with the factory firmware'),
    ('bootloader-daflasher', 'bootloader-daflasher-{board}-*.zip',
     'Install the wasp-os bootloader with DaFlasher'),
    ('apps', 'wasp-os-apps-*.json',
     'All apps and watch faces, compiled: wasptool apps and the companion pick from them'),
    ('bootloader-hex', 'bootloader.hex',
     'The bootloader and SoftDevice, to flash with a debugger (SWD)'),
)
BOARDS = {'pinetime': 'Pine64 PineTime', 'p8': 'Colmi P8'}

# Format 2 lists the files of each board under "boards"; format 1 had
# the PineTime's files, under their old names, directly in the release
MANIFEST_FORMAT = 2
OLD_NAMES = {'micropython.zip': 'firmware',
             'reloader.zip': 'reloader',
             'reloader-mcuboot.zip': 'reloader-mcuboot',
             'reloader-factory.zip': 'reloader-factory',
             'bootloader-daflasher.zip': 'bootloader-daflasher',
             'bootloader.hex': 'bootloader-hex'}


def upgrade(manifest):
    """A format 1 manifest as format 2."""
    if manifest.get('format') == MANIFEST_FORMAT:
        return manifest
    for r in manifest['releases']:
        files = {OLD_NAMES[name]: dict(name=name, **f)
                 for name, f in r.pop('files').items() if name in OLD_NAMES}
        board = {'files': files}
        if 'bootloader' in r:
            board['bootloader'] = r.pop('bootloader')
        r['boards'] = {'pinetime': board}
    manifest['format'] = MANIFEST_FORMAT
    return manifest


def run(*cmd, **kwargs):
    return subprocess.run(cmd, check=True, cwd=TREE, text=True, **kwargs)


def git(*args, cwd=None):
    return subprocess.run(('git',) + args, check=True, cwd=cwd or TREE,
                          text=True, capture_output=True).stdout.strip()


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(65536), b''):
            h.update(block)
    return h.hexdigest()


def read_version():
    """The version the firmware reports, as written by the Makefile."""
    scope = {}
    with open(os.path.join(TREE, 'wasp', 'version.py')) as f:
        exec(f.read(), scope)
    return scope['VERSION']


def default_notes(manifest, commit):
    """The commit subjects since the last release, if git knows it."""
    if not manifest['releases']:
        return ''
    last = manifest['releases'][0].get('commit')
    try:
        log = git('log', '--no-merges', '--format=%s', f'{last}..{commit}')
    except subprocess.CalledProcessError:
        return ''
    return '\n'.join('- ' + s for s in log.splitlines())


def board_files(board, version, build, release_dir):
    """Copy a board's files into the release and describe them."""
    files = {}
    for role, pattern, _ in FILES:
        matches = glob.glob(os.path.join(build, pattern.format(board=board)))
        if not matches:
            continue
        # The newest build; sorting the names puts 0.4-99 after 0.4-334
        src = max(matches, key=os.path.getmtime)
        name = os.path.basename(src)
        if name == 'bootloader.hex':
            name = f'bootloader-{board}-{version}.hex'
        dst = os.path.join(release_dir, name)
        shutil.copyfile(src, dst)
        files[role] = {
            'name': name,
            'url': f'releases/{version}/{name}',
            'size': os.path.getsize(dst),
            'sha256': sha256(dst),
        }
    entry = {'files': files}
    bootloader = os.path.join(TREE, 'bootloader')
    if 'bootloader-hex' in files and os.path.exists(os.path.join(bootloader, '.git')):
        entry['bootloader'] = git('describe', '--tags', '--always', cwd=bootloader)
    return entry


def add_release(manifest, version, commit, notes, builds, release_dir):
    """Add the release, with builds as {board: build directory}."""
    os.makedirs(release_dir, exist_ok=True)
    release = {
        'version': version,
        'date': datetime.date.today().isoformat(),
        'commit': commit,
        'notes': notes,
        'boards': {board: board_files(board, version, build, release_dir)
                   for board, build in builds.items()},
    }
    manifest['releases'] = [release] + [
            r for r in manifest['releases'] if r['version'] != version]
    manifest['latest'] = version


def size(n):
    return f'{n / 1024:.0f} KiB'


def render_notes(notes):
    """Notes in the Markdown of the news, under the release's heading."""
    return news.markdown(notes, level=1)


def render_files(release):
    """A table of files per board."""
    out = []
    for board, entry in release['boards'].items():
        rows = []
        for role, _, purpose in FILES:
            f = entry['files'].get(role)
            if not f:
                continue
            rows.append(
                f'<tr><td><a href="../{html.escape(f["url"])}">'
                f'{html.escape(f["name"])}</a></td>'
                f'<td>{purpose}</td><td class="num">{size(f["size"])}</td></tr>'
                f'<tr class="sum"><td colspan="3">sha256 '
                f'<code>{f["sha256"]}</code></td></tr>')
        out.append(f'<h3>{html.escape(BOARDS.get(board, board))}</h3>'
                   '<table>' + ''.join(rows) + '</table>')
    return '\n'.join(out)


def render_index(manifest):
    with open(os.path.join(ROOT, 'tools', 'site', 'builds.html.in')) as f:
        template = f.read()
    releases = manifest['releases']
    latest = releases[0]
    older = ''.join(
        f'<li><a href="../releases/{html.escape(r["version"])}/">'
        f'{html.escape(r["version"])}</a> <span class="date">{r["date"]}'
        '</span></li>' for r in releases[1:])
    values = {
        'version': html.escape(latest['version']),
        'date': latest['date'],
        'commit_url': f'{SOURCE_URL}/commit/{latest["commit"]}',
        'commit': latest['commit'][:7],
        'notes': render_notes(latest['notes']) or '<p>No notes.</p>',
        'files': render_files(latest),
        'older': f'<h2>Older builds</h2><ul>{older}</ul>' if older else '',
        'source_url': SOURCE_URL,
        'docs_url': DOCS_URL,
    }
    for key, value in values.items():
        template = template.replace('{{' + key + '}}', value)
    return template


def render_release_index(release):
    """A plain list of the files of one release, for releases/<v>/."""
    v = html.escape(release['version'])
    lists = ''.join(
        f'<h2>{html.escape(BOARDS.get(board, board))}</h2><ul>' + ''.join(
            f'<li><a href="{html.escape(f["name"])}">{html.escape(f["name"])}</a> '
            f'({size(f["size"])}, sha256 <code>{f["sha256"]}</code>)</li>'
            for f in entry['files'].values()) + '</ul>'
        for board, entry in release['boards'].items())
    return (f'<!doctype html><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width">'
            f'<title>wasp-os {v}</title>'
            f'<h1>wasp-os {v}</h1><p>Built {release["date"]}. '
            f'<a href="../../builds/">All builds</a></p>{lists}\n')


def check_build(args, board, build):
    """Build the firmware for the board if asked, and return its version."""
    if not args.no_build:
        run('make', '-j8', f'BOARD={board}', f'PYTHON={sys.executable}',
            'micropython')
    version = read_version()
    firmware = os.path.join(build, f'wasp-os-{board}-{version}.zip')
    if not os.path.exists(firmware):
        sys.exit(f'{firmware} is missing: build it first')
    if os.path.getmtime(firmware) < \
            os.path.getmtime(os.path.join(TREE, 'wasp', 'version.py')):
        sys.exit(f'{firmware} is older than version {version}: '
                 'build it again')
    if not args.allow_dirty:
        if version.endswith('-dirty'):
            sys.exit(f'{version} was built with uncommitted changes')
        # As the Makefile names it; a tagged build has no -g<sha> to check
        if git('describe', '--tags', '--always',
               '--dirty').removeprefix('v') != version:
            sys.exit(f'{version} was not built from this commit')
    return version


def build_simulator(site, micropython=None):
    """Build the browser simulator, which the landing page links to."""
    run('make', 'browser', f'PYTHON={sys.executable}',
        f'OUT={os.path.join(os.path.abspath(site), "simulator")}',
        *([f'MICROPYTHON={os.path.abspath(micropython)}'] if micropython else []))


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--upload', metavar='HOST:DIR',
                   help='copy the site there with rsync over ssh')
    p.add_argument('--notes', help='release notes (default: the commit '
                   'subjects since the last release)')
    p.add_argument('--notes-file', type=argparse.FileType('r'),
                   help='read the release notes from this file')
    p.add_argument('--site-only', action='store_true',
                   help='only update the pages, without adding a release')
    p.add_argument('--board', action='append', choices=sorted(BOARDS),
                   help='a board to publish (default: pinetime; repeat '
                        'for more)')
    p.add_argument('--no-build', action='store_true',
                   help='publish build-<board>/ as it is')
    p.add_argument('--allow-dirty', action='store_true',
                   help='publish a build with uncommitted changes')
    p.add_argument('--site', default=os.path.join(ROOT, 'build-site'),
                   help='where to keep the site (default: build-site/)')
    p.add_argument('--tree', metavar='DIR',
                   help='the wasp-os tree to build and publish from '
                        '(default: the one this script is in)')
    p.add_argument('--micropython', metavar='DIR',
                   help='serve the simulator\'s MicroPython from the site: a '
                        'directory with micropython.mjs and micropython.wasm '
                        '(default: the page loads it from the npm CDN, unless '
                        'the server has it already)')
    args = p.parse_args()
    global TREE
    if args.tree:
        TREE = os.path.abspath(args.tree)

    if git('status', '--porcelain', '--untracked-files=no') and \
            not args.allow_dirty:
        sys.exit('There are uncommitted changes; commit them first, or '
                 'pass --allow-dirty')

    boards = args.board or ['pinetime']
    builds = {b: os.path.join(TREE, f'build-{b}') for b in boards}
    if not args.site_only:
        versions = {check_build(args, b, build) for b, build in builds.items()}
        if len(versions) > 1:
            sys.exit(f'The boards were built from different versions: '
                     f'{", ".join(sorted(versions))}')
        version = versions.pop()

    site = args.site
    os.makedirs(site, exist_ok=True)
    manifest_path = os.path.join(site, 'releases.json')
    if args.upload:
        # Start from the releases on the server; it may not have any yet
        host_dir = args.upload.rstrip('/')
        fetch = subprocess.run(('rsync', '-t', host_dir + '/releases.json',
                                manifest_path), cwd=ROOT, text=True,
                               capture_output=True)
        if fetch.returncode:
            if 'No such file' not in fetch.stderr:
                sys.exit(fetch.stderr)
            print('There is no releases.json on the server yet')
    try:
        with open(manifest_path) as f:
            manifest = upgrade(json.load(f))
    except FileNotFoundError:
        manifest = {'format': MANIFEST_FORMAT, 'releases': []}

    if args.site_only:
        if not manifest['releases']:
            sys.exit('There are no releases yet: publish one first')
    else:
        commit = git('rev-parse', 'HEAD')
        if args.notes_file:
            # A news article will do: its title and date are left out
            notes = news.split(args.notes_file.read())[1]
        elif args.notes is not None:
            notes = args.notes
        else:
            notes = default_notes(manifest, commit)

        release_dir = os.path.join(site, 'releases', version)
        add_release(manifest, version, commit, notes, builds, release_dir)
        with open(os.path.join(release_dir, 'index.html'), 'w') as f:
            f.write(render_release_index(manifest['releases'][0]))
        with open(manifest_path + '.tmp', 'w') as f:
            json.dump(manifest, f, indent=1)
            f.write('\n')
        os.replace(manifest_path + '.tmp', manifest_path)
    builds_page = os.path.join(site, 'builds', 'index.html')
    os.makedirs(os.path.dirname(builds_page), exist_ok=True)
    with open(builds_page, 'w') as f:
        f.write(render_index(manifest))
    # The landing page and its pictures, the style sheet and the pages
    # that talk to the watch
    shutil.copytree(os.path.join(ROOT, 'tools', 'site'), site,
                    ignore=shutil.ignore_patterns('*.in', '*.md', 'tests'),
                    dirs_exist_ok=True)
    # The news pages and feed, and the latest news on the landing page
    articles = news.write(os.path.join(ROOT, 'tools', 'site', 'news'),
                          site, SITE_URL)
    landing = os.path.join(site, 'index.html')
    with open(landing, encoding='utf-8') as f:
        page = f.read()
    with open(landing, 'w', encoding='utf-8') as f:
        f.write(page.replace('<!-- news -->', news.render_list(
            articles, limit=3, root='news/')))
    build_simulator(site, args.micropython)
    print(f'Updated the pages in {site}' if args.site_only else
          f'Added {version} to {site}')

    if args.upload:
        # Not --delete: the server keeps releases this site does not have.
        # releases.json and the builds page go last, so that they never
        # point at files that are not there yet.
        run('rsync', '-rt', '--chmod=D755,F644', '--exclude=releases.json',
            '--exclude=/builds/index.html', site + '/', host_dir + '/')
        run('rsync', '-t', '--chmod=F644', manifest_path, host_dir + '/')
        run('rsync', '-t', '--chmod=F644', builds_page, host_dir + '/builds/')
        print(f'Uploaded to {args.upload}; see {SITE_URL}')


if __name__ == '__main__':
    main()
