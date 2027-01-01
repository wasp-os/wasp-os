# SPDX-License-Identifier: LGPL-3.0-or-later
"""The wasptool command."""

import argparse
import asyncio
import contextlib
import io
import json
import logging
import os
import sys
import time

from bleak.exc import BleakError

from wasptool import __version__, ble, dafit, dfu, image, releases, romfs, watch
from wasptool.repl import Repl, ReplError


def progress_bar(label):
    """A progress callback that draws a bar on a terminal, or nothing."""
    if not sys.stderr.isatty():
        return None
    print(label, file=sys.stderr)

    def draw(done, total):
        pct = 100 * done // total if total else 100
        bar = '#' * (pct // 2) + '.' * (50 - pct // 2)
        if total < 1024:
            size = f'{done} of {total} bytes'
        else:
            size = f'{done // 1024} of {total // 1024} KB'
        print(f'\r[{bar}] {pct:3d}% ({size})',
              end='\n' if done >= total else '', file=sys.stderr, flush=True)
    return draw


@contextlib.asynccontextmanager
async def session(args, resume=True):
    """Connect, enter the raw REPL, and set the watch running afterwards."""
    console = await ble.connect(args.device, args.retries, args.timeout)
    if args.verbose:
        console.echo = lambda d: print(f'<<< {d!r}', file=sys.stderr)
    try:
        repl = Repl(console)
        await repl.enter()
        try:
            yield repl
        except BaseException:
            # A watch left in the raw REPL ignores Gadgetbridge
            if console.connected:
                with contextlib.suppress(BleakError, OSError):
                    await repl.leave()
            raise
        # A watch that restarts (see watch.reset) has gone
        if resume and not repl.restarted:
            await watch.resume(repl)
    finally:
        await console.close()


def _duration(secs):
    mins, secs = divmod(int(secs), 60)
    hours, mins = divmod(mins, 60)
    days, hours = divmod(hours, 24)
    return (f'{days}d ' if days else '') + f'{hours:02d}:{mins:02d}:{secs:02d}'


async def cmd_scan(args):
    found = await ble.scan(args.timeout)
    for device, adv, state in sorted(found, key=lambda f: -f[1].rssi):
        print(f'{device.address}  {adv.rssi:4d} dBm  {device.name or "":<12} '
              f'{ble.STATES[state]}')
    for state in sorted({s for _, _, s in found}):
        if state in ble.ADVICE:
            print(f'{ble.STATES[state].capitalize()}: {ble.ADVICE[state]}',
                  file=sys.stderr)
    if not found:
        print('No watches found: none running wasp-os, waiting in a '
              'bootloader or running InfiniTime', file=sys.stderr)
        return 1


def describe_hang(hang):
    """A (label, text) row for watch.last_hang.

    The report is (pc, lr, xpsr, ms since the last alive()); firmware
    since November 2026 adds whether the button was held, which makes it
    a long press into the bootloader rather than a hang.
    """
    pc, lr, xpsr, ms = hang[:4]
    if len(hang) > 4 and hang[4]:
        return ('Last reset', 'long press on the button')
    if xpsr == 0:
        where = 'a fatal error'
    elif xpsr & 0x1ff == 0:
        where = 'not in an interrupt'
    else:
        where = f'in exception {xpsr & 0x1ff}'
    return ('Last hang', f'pc {pc:#x}, lr {lr:#x}, {where}, '
                         f'{ms} ms after the last alive()')


async def cmd_info(args):
    async with session(args) as repl:
        facts = await watch.info(repl)
        facts['address'] = repl.stream.address
        facts['name'] = repl.stream.name
    if args.json:
        print(json.dumps(facts, indent=2))
        return

    battery = f"{facts['battery']}% ({facts['voltage_mv'] / 1000:.2f} V)"
    if facts['charging']:
        battery += ', charging'
    flash = facts['flash_free']
    rows = (
        ('Version', facts['version'] or 'unknown (too old to say)'),
        ('Board', facts['board']),
        ('MicroPython', facts['micropython']),
        ('Bootloader', facts.get('bootloader') or '-'),
        ('Address', f"{facts['address']} ({facts['name']})"),
        ('Battery', battery),
        ('Uptime', _duration(facts['uptime'])),
        ('Time', facts['time'].replace('T', ' ')),
        ('RAM free', f"{facts['ram_free'] // 1024} KB"),
        ('Flash free', '-' if flash is None else f'{flash // 1024} KB'),
    )
    if facts.get('last_hang'):
        rows += (describe_hang(facts['last_hang']),)
    for label, value in rows:
        print(f'{label:<12} {value}')


async def cmd_rtc(args):
    async with session(args) as repl:
        if args.action == 'set':
            await watch.set_time(repl)
        drift = await watch.time_drift(repl)
    if drift == 0:
        print('The watch is on time')
    else:
        side = 'ahead' if drift > 0 else 'behind'
        print(f'The watch is {abs(drift)} s {side}'
              + ('' if args.action == 'set' else ': use "wasptool rtc set"'))


async def cmd_notify(args):
    async with session(args) as repl:
        await watch.notify(repl, args.title, args.body, args.id)


DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
REPEATS = {'once': 0, 'daily': 0x7f, 'weekdays': 0x1f, 'weekends': 0x60}
ALARM_ON = 0x80


def parse_time(text):
    """'7:30' as (7, 30)."""
    try:
        hour, minute = (int(t) for t in text.split(':'))
    except ValueError:
        raise argparse.ArgumentTypeError(f'{text!r} is not a time like 7:30')
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise argparse.ArgumentTypeError(f'{text!r} is not a time of day')
    return hour, minute


def parse_days(text):
    """'weekdays', or a list like 'mon,wed', as a mask of days."""
    if text.lower() in REPEATS:
        return REPEATS[text.lower()]
    mask = 0
    for day in text.lower().split(','):
        found = [i for i, d in enumerate(DAYS)
                 if len(day) >= 2 and d.lower().startswith(day)]
        if len(found) != 1:
            raise argparse.ArgumentTypeError(
                    f'{day!r} is not a day: use for example mon,wed, '
                    'or one of ' + ', '.join(REPEATS))
        mask |= 1 << found[0]
    return mask


def format_days(mask):
    mask &= 0x7f
    for name, m in REPEATS.items():
        if mask == m:
            return name
    return ','.join(d for i, d in enumerate(DAYS) if mask & (1 << i))


def print_alarms(alarms):
    if not alarms:
        print('No alarms')
    for hour, minute, days in alarms:
        state = 'on' if days & ALARM_ON else 'off'
        print(f'{hour:2d}:{minute:02d}  {state:<3}  {format_days(days)}')


async def cmd_alarm(args):
    async with session(args) as repl:
        alarms = await watch.alarms(repl)
        if args.action == 'set':
            days = args.days | (0 if args.off else ALARM_ON)
            same = [i for i, a in enumerate(alarms) if a[:2] == args.time]
            if same:
                alarms[same[0]] = (*args.time, days)
            elif len(alarms) >= 4:
                print('The watch has room for four alarms: '
                      'unset one first', file=sys.stderr)
                return 1
            else:
                alarms.append((*args.time, days))
        elif args.action == 'unset':
            if args.time == 'all':
                kept = []
            else:
                kept = [a for a in alarms if a[:2] != args.time]
                if len(kept) == len(alarms):
                    print('There is no alarm at {}:{:02d}'.format(*args.time),
                          file=sys.stderr)
                    return 1
            alarms = kept
        if args.action != 'list':
            await watch.set_alarms(repl, alarms)
    print_alarms(alarms)


def _face_key(name):
    return name.lower().replace('_', '').replace('-', '').replace(' ', '')


async def cmd_face(args):
    async with session(args) as repl:
        faces, current = await watch.faces(repl)
        if args.name:
            found = [f for f in faces if _face_key(f) == _face_key(args.name)]
            if not found:
                print(f'There is no watch face {args.name!r}: choose from '
                      + ', '.join(faces), file=sys.stderr)
                return 1
            await watch.set_face(repl, found[0])
            current = found[0]
    for face in faces:
        print(('* ' if face == current else '  ') + face)


async def _run(args, chunks):
    async with session(args) as repl:
        for chunk in chunks:
            try:
                out = await repl.exec(chunk, timeout=args.exec_timeout)
            except ReplError as e:
                print(e.traceback, end='', file=sys.stderr)
                return 1
            print(out, end='', flush=True)


async def cmd_eval(args):
    return await _run(args, [args.code])


async def cmd_exec(args):
    with open(args.file) as f:
        return await _run(args, watch.chunks(f.read()))


async def cmd_push(args):
    with open(args.local, 'rb') as f:
        data = f.read()
    remote = args.remote or os.path.basename(args.local)
    async with session(args) as repl:
        await watch.push(repl, data, remote, progress_bar(f'{args.local} -> {remote}'))


async def cmd_romfs(args):
    with open(args.image, 'rb') as f:
        data = f.read()
    image_version = romfs.version_of(data)
    async with session(args) as repl:
        version = await watch.version(repl)
        if image_version != version and not args.force:
            print(f'{args.image} is for wasp-os {image_version}, the watch runs {version}: '
                  'the watch would not use it (--force writes it anyway)', file=sys.stderr)
            return 1
        await watch.write_romfs(repl, data, progress_bar(f'{args.image} -> ROMFS'))
    print('Written: the watch is restarting')


async def _catalog(args, repl, version):
    """The catalogue for the watch's firmware: from --catalog, a file or
    URL, or else the one published with that build."""
    if args.catalog:
        if args.catalog.startswith(('http://', 'https://')):
            data = releases._get(args.catalog)
        else:
            with open(args.catalog, 'rb') as f:
                data = f.read()
        catalog = json.loads(data)
    else:
        manifest = releases.fetch()
        board = await watch.board(repl)
        release = next((r for r in releases.for_board(manifest, board)
                        if r['version'] == version), None)
        if release is None:
            raise romfs.CatalogError(f'wasp-os {version} is not published: '
                                     'give its catalogue with --catalog')
        catalog = json.loads(releases.download(manifest, release, board, 'apps'))
    if catalog['version'] != version:
        raise romfs.CatalogError(f'The catalogue is for wasp-os {catalog["version"]}, '
                                 f'the watch runs {version}')
    return catalog


async def cmd_apps(args):
    async with session(args) as repl:
        version = await watch.version(repl)
        installed = await watch.installed_apps(repl) or {
            'apps': [], 'watchfaces': [], 'quick_ring': []}
        try:
            catalog = await _catalog(args, repl, version)
        except (romfs.CatalogError, releases.ReleaseError, OSError) as e:
            if args.action != 'list':
                print(e, file=sys.stderr)
                return 1
            catalog = None
        apps = list(installed['apps'])
        face = (installed['watchfaces'] or ['clock'])[0]
        quick = list(installed['quick_ring'])

        if args.action == 'list':
            print('Watch face:', face)
            print('Apps:', ', '.join(apps) or '-')
            if catalog:
                def describe(a):
                    size = 'built in' if a.get('builtin') else '%d bytes' % a['size']
                    return f'{a["module"]} ({size})'
                rest = [a for a in catalog['apps'] if a['module'] not in apps + [face]]
                print('Other watch faces:', ', '.join(describe(a) for a in rest
                                                      if a['kind'] == 'face') or '-')
                print('Other apps:', ', '.join(describe(a) for a in rest
                                               if a['kind'] == 'app') or '-')
                try:
                    used = len(romfs.build(catalog, apps, face, quick))
                    print(f'Room: {used} of {catalog["romfs_size"]} bytes used, '
                          f'{catalog["romfs_size"] - used} free')
                except romfs.CatalogError as e:
                    print('Room:', e)
            return 0

        try:
            for name in args.names:
                entry = romfs.find(catalog, name)
                m = entry['module']
                if entry['kind'] == 'face':
                    # One watch face: adding one replaces it, removing it
                    # goes back to the one in the firmware
                    if args.action == 'add':
                        face = m
                    elif m == face:
                        face = 'clock'
                elif args.action == 'add':
                    if m not in apps:
                        apps.append(m)
                    if args.quick_ring and m not in quick:
                        quick.append(m)
                elif m in apps:
                    apps.remove(m)
            data = romfs.build(catalog, apps, face, quick)
        except romfs.CatalogError as e:
            print(e, file=sys.stderr)
            return 1
        print(f'Watch face: {face}; apps: {", ".join(apps) or "-"} '
              f'({len(data)} of {catalog["romfs_size"]} bytes)')
        await watch.write_romfs(repl, data, progress_bar('Apps -> ROMFS'))
    print('Written: the watch is restarting')


async def cmd_pull(args):
    local = args.local or os.path.basename(args.remote)
    if os.path.exists(local) and not args.force:
        print(f'{local} exists: use --force to overwrite it', file=sys.stderr)
        return 1
    async with session(args) as repl:
        data = await watch.pull(repl, args.remote, progress_bar(f'{args.remote} -> {local}'))
    with open(local, 'wb') as f:
        f.write(data)


async def cmd_gallery(args):
    if args.action == 'add':
        data = image.convert(args.image, fit=args.fit)
        name = args.name or image.name_for(args.image)
    async with session(args) as repl:
        if args.action == 'add':
            await watch.add_image(repl, data, name,
                                  progress_bar(f'{args.image} -> gallery/{name}'))
        elif args.action == 'remove':
            if args.name not in await watch.images(repl):
                print(f'There is no image {args.name} in the gallery', file=sys.stderr)
                return 1
            await watch.remove_image(repl, args.name)
        names = await watch.images(repl)
    print('\n'.join(names) if names else 'The gallery is empty.')


async def cmd_console(args):
    from wasptool.console import interact
    console = await ble.connect(args.device, args.retries, args.timeout)
    print(f'Connected to {console.name} ({console.address}). '
          'Exit with Ctrl-X.', file=sys.stderr)
    try:
        await interact(console)
    finally:
        await console.close()


async def cmd_wipe(args):
    async with session(args, resume=False) as repl:
        await watch.wipe(repl)
        print(f'Wiped /flash on {repl.stream.name}: '
              'it is formatted afresh while the watch restarts', file=sys.stderr)
        await watch.reset(repl)
        await asyncio.sleep(0.5)


async def cmd_reset(args):
    async with session(args, resume=False) as repl:
        await watch.reset(repl, args.bootloader)
        await asyncio.sleep(0.5)


async def cmd_ota(args):
    await _ota(args, args.file)


async def cmd_dafit(args):
    with open(args.file, 'rb') as f:
        image = f.read()
    device = await dafit.find(args.device, args.timeout + 5)
    print(f'Found {getattr(device, "name", None) or device} on the stock firmware: '
          'sending the image, then it restarts into its bootloader',
          file=sys.stderr)
    flasher = dafit.Flasher(device, image, progress_bar('Sending'))
    start = time.monotonic()
    await flasher.run(args.timeout)
    secs = int(time.monotonic() - start)
    print(f'Sent in {secs // 60} min {secs % 60} s: the watch is installing '
          'it. When it shows its coloured squares, continue with '
          'wasptool scan', file=sys.stderr)


def _check_board(args, tag, board):
    """Refuse a package built for another board, unless told to send it."""
    if not tag or not board or tag['board'] == board:
        return
    why = f"{tag['board']}, but the watch is a {board}"
    if not getattr(args, 'force', False):
        raise watch.NotAvailable(
            f'This package is for the {why}: not sending it'
            + (' (--force sends it anyway)' if hasattr(args, 'force') else ''))
    print(f'Sending a package for the {why}, as told', file=sys.stderr)


async def _into_bootloader(args, tag):
    """Check the package's board against the watch running wasp-os, and
    restart it into its bootloader. Returns the watch's address."""
    async with session(args, resume=False) as repl:
        address = repl.stream.address
        _check_board(args, tag, await watch.board(repl))
        if getattr(args, 'wipe', False):
            await watch.wipe(repl)
            print(f'Wiped /flash on {repl.stream.name}: '
                  'the new firmware formats it on its first boot', file=sys.stderr)
        print(f'Rebooting {repl.stream.name} ({address}) into the bootloader',
              file=sys.stderr)
        await watch.reset(repl, bootloader=True)
        await asyncio.sleep(0.5)
    return address


async def _ota(args, package, installing=False):
    """Update the firmware from a DFU zip (a path, or a file object).

    installing: the watch, args.device, does not run wasp-os, so there is
    no console to put it into the bootloader with.
    """
    image, init = dfu.read_package(package)
    mode, sd_size, bl_size = dfu.package_mode(package)
    tag = dfu.package_tag(package)
    checked = False
    if installing:
        address = args.device
    else:
        try:
            address = dfu.after_reset(await _into_bootloader(args, tag))
            checked = True
        except ble.NotFound:
            # Perhaps it is in the bootloader already
            print('No watch running wasp-os found, '
                  'looking for one in its bootloader', file=sys.stderr)
            address = args.device
        await asyncio.sleep(2)

    updater = dfu.Updater(address, image, init, progress_bar('Updating'),
                          mode, sd_size, bl_size)
    start = time.monotonic()
    await updater.connect(args.retries, args.timeout)
    try:
        kind = ('softdevice_bootloader' if mode != dfu.APPLICATION
                else dfu.image_kind(image))
        target = getattr(updater, 'target', None)
        if target in ble.STATES:
            print(f'Found {ble.STATES[target]}', file=sys.stderr)
        # The P8b has the P8's bootloader, so its name cannot tell them apart
        if not checked and not (tag and tag['board'] == 'p8b'
                                and updater.board == 'p8'):
            _check_board(args, tag, updater.board)
        # Only a watch named by the user gets what it is given, and only
        # if this is sure to be that watch
        if (why := dfu.mismatch(kind, target)) and not (args.named and address):
            raise dfu.DfuError(why)
        if kind == 'mcuboot' and target == 'infinitime' and not installing:
            print('Installing wasp-bootloader over InfiniTime. The pine cone '
                  'on the watch turns white as it goes; when the wasp-os logo '
                  'appears, wasptool update installs wasp-os',
                  file=sys.stderr)
        await updater.run()
    finally:
        await updater.close()
    secs = int(time.monotonic() - start)
    print(f'Updated in {secs // 60} min {secs % 60} s: the watch is restarting',
          file=sys.stderr)


def _confirm(question):
    if not sys.stdin.isatty():
        raise watch.NotAvailable('not updating without asking: '
                                 'pass --yes to update anyway')
    return input(question + ' [y/N] ').strip().lower() in ('y', 'yes')


async def cmd_update(args):
    manifest = releases.fetch(args.url)
    try:
        async with session(args) as repl:
            current = await watch.version(repl)
            board = args.board or await watch.board(repl)
            name, address = repl.stream.name, repl.stream.address
    except ble.NotFound as e:
        return await _install(args, manifest, e)
    if not board:
        raise watch.NotAvailable('Cannot tell which board the watch is: '
                                 'say so with --board')
    target = releases.latest(manifest, board)
    new = releases.newer(manifest, current, board)
    print(f'{name} is a {board} and runs {current or "a version too old to say"}; '
          f'the latest build is {target["version"]} ({target["date"]})')
    if not args.force:
        if current == target['version']:
            print('The watch is up to date')
            return
        if not new:
            print('The watch runs a newer build: nothing to update')
            return
    for r in new:
        print(f'\n{r["version"]} ({r["date"]})')
        for line in (r.get('notes') or 'No notes.').splitlines():
            print('  ' + line)
    if args.check:
        return
    print()
    if not args.yes and not _confirm(f'Update to {target["version"]}?'):
        return 1

    data = releases.download(manifest, target, board)
    print(f'Downloaded {releases.file_of(target, board)["name"]} '
          f'({len(data) // 1024} KB), its sha256 matches', file=sys.stderr)
    # The watch we just talked to, without scanning again
    args.device = args.device or address
    await _ota(args, io.BytesIO(data))


# How long the reloader may take to replace InfiniTime's bootloader
RELOADER_TIMEOUT = 600


async def _install(args, manifest, not_found):
    """Install the latest build on a watch that does not run wasp-os: one
    waiting in wasp-bootloader, or one running InfiniTime, which gets
    wasp-bootloader first."""
    print('No watch running wasp-os found, looking for one to install it on',
          file=sys.stderr)
    found = [f for f in await ble.scan()
             if not args.device or ble.matches(f[0], f[1], args.device)]
    ready = [f for f in found if f[2] in ('bootloader', 'infinitime')]
    if not ready:
        for _, _, state in found:
            if state in ble.ADVICE:
                raise watch.NotAvailable(f'Found {ble.STATES[state]}. '
                                         + ble.ADVICE[state])
        raise not_found
    if len(ready) > 1:
        raise watch.NotAvailable('There is more than one watch to install '
                                 'wasp-os on: pick one with --device '
                                 '(wasptool scan lists them)')
    device, adv, state = ready[0]
    name = device.name or adv.local_name or device.address
    board = args.board or ble.board_of(device, adv)
    if not board:
        raise watch.NotAvailable(f'Cannot tell which board {name} is: '
                                 'say so with --board')
    target = releases.latest(manifest, board)
    # The bootloader files are not in every release: take the newest
    sources = {'firmware': target}
    if state == 'infinitime':
        sources = {'reloader-mcuboot': releases.latest_with(
                       manifest, board, 'reloader-mcuboot'), **sources}
    print(f'{name} ({device.address}) is a {board}, {ble.STATES[state]}; '
          f'the latest build is {target["version"]} ({target["date"]})')
    if state == 'infinitime':
        print('Installing wasp-os replaces InfiniTime, in two steps: '
              'wasp-bootloader, then wasp-os. Charge the watch fully first: '
              'a sealed watch that runs out of power while installing is '
              'hard to recover')
    if args.check:
        return
    print()
    if not args.yes and not _confirm(f'Install wasp-os {target["version"]} '
                                     f'on {name}?'):
        return 1

    files = {}
    for role, release in sources.items():
        files[role] = releases.download(manifest, release, board, role)
        print(f'Downloaded {releases.file_of(release, board, role)["name"]} '
              f'({len(files[role]) // 1024} KB), its sha256 matches',
              file=sys.stderr)
    args.device = device.address
    if state == 'infinitime':
        await _ota(args, io.BytesIO(files['reloader-mcuboot']), installing=True)
        print('Waiting for wasp-bootloader: the pine cone on the watch turns '
              'white, then the wasp-os logo appears. This takes a few minutes',
              file=sys.stderr)
        args.device = (await _wait_for_bootloader(device.address)).address
    await _ota(args, io.BytesIO(files['firmware']), installing=True)


async def _wait_for_bootloader(address, timeout=RELOADER_TIMEOUT):
    """The watch once wasp-bootloader advertises on it."""
    deadline = time.monotonic() + timeout
    while (left := deadline - time.monotonic()) > 0:
        try:
            device, adv = await dfu.find(dfu.after_reset(address), min(left, 30))
        except dfu.DfuError:
            continue
        if ble.state(device, adv) == 'bootloader':
            return device
        await asyncio.sleep(5)
    raise dfu.DfuError('wasp-bootloader did not appear: if the watch shows '
                       'the wasp-os logo, run wasptool update again')


def parser():
    p = argparse.ArgumentParser(
            prog='wasptool',
            description='Talk to a wasp-os watch over Bluetooth.')
    p.add_argument('--version', action='version', version=f'%(prog)s {__version__}')

    def options(p, default):
        """The options that go before or after the command."""
        p.add_argument('-d', '--device', metavar='NAME|ADDRESS',
                       default=default(None),
                       help='the watch to use (default: the first one found)')
        p.add_argument('--retries', type=int, default=default(3),
                       help='connection attempts before giving up (default: 3)')
        p.add_argument('--timeout', type=float, default=default(10.0),
                       help='seconds to scan, or to connect (default: 10)')
        p.add_argument('-v', '--verbose', action='store_true',
                       default=default(False),
                       help='show what goes on, including the console traffic')

    options(p, lambda d: d)
    # After the command they must not reset what was given before it
    common = argparse.ArgumentParser(add_help=False)
    options(common, lambda d: argparse.SUPPRESS)
    sub = p.add_subparsers(dest='command', required=True, metavar='COMMAND')

    def command(name, func, help):
        c = sub.add_parser(name, help=help, description=help, parents=[common])
        c.set_defaults(func=func)
        return c

    command('scan', cmd_scan, 'list the wasp-os watches in range')

    c = command('info', cmd_info, 'show the version, battery, memory and more')
    c.add_argument('--json', action='store_true', help='print it as JSON')

    c = command('rtc', cmd_rtc, "check the watch's clock, or set it")
    c.add_argument('action', nargs='?', choices=('check', 'set'), default='check')

    c = command('alarm', cmd_alarm, 'show, set or unset alarms')
    alarm = c.add_subparsers(dest='action', metavar='ACTION')
    c.set_defaults(action='list')
    alarm.add_parser('list', help='show the alarms (the default)', parents=[common])
    a = alarm.add_parser('set', help='add an alarm, or change the one at that time',
                         description='Add an alarm, or change the one at that time.',
                         parents=[common])
    a.add_argument('time', type=parse_time, help='for example 7:30')
    a.add_argument('--days', type=parse_days, default=0,
                   help='when to repeat: ' + ', '.join(REPEATS)
                        + ', or days like mon,wed (default: once)')
    a.add_argument('--off', action='store_true',
                   help='keep it, but switched off')
    a = alarm.add_parser('unset', help='remove the alarm at that time',
                         description='Remove the alarm at that time.',
                         parents=[common])
    a.add_argument('time', help="for example 7:30, or 'all'",
                   type=lambda t: t if t == 'all' else parse_time(t))

    c = command('face', cmd_face, 'show the watch faces, or choose one')
    c.add_argument('name', nargs='?', help='the watch face to use')

    c = command('notify', cmd_notify, 'show a notification on the watch')
    c.add_argument('title')
    c.add_argument('body')
    c.add_argument('--id', type=int, default=1,
                   help='a new notification with the same id replaces it')

    for name, func, help, arg in (
            ('eval', cmd_eval, 'run Python code on the watch', 'code'),
            ('exec', cmd_exec, 'run a Python file on the watch', 'file')):
        c = command(name, func, help)
        c.add_argument(arg)
        c.add_argument('--exec-timeout', type=float, default=30.0, metavar='SECS',
                       help='seconds to wait for it to finish (default: 30)')

    c = command('push', cmd_push, 'copy a file to the watch')
    c.add_argument('local')
    c.add_argument('remote', nargs='?', help='default: the same name, in /flash')

    c = command('romfs', cmd_romfs,
                'replace the apps in the ROMFS with an image from make romfs')
    c.add_argument('image', help='for example build-pinetime/romfs.img')
    c.add_argument('--force', action='store_true',
                   help='write an image built for another firmware version')

    c = command('apps', cmd_apps,
                'list the watch face and apps in the ROMFS, add or remove apps, '
                'or change the watch face')
    c.add_argument('action', nargs='?', choices=('list', 'add', 'remove'), default='list')
    c.add_argument('names', nargs='*', metavar='NAME',
                   help='for example snake, or WeekClock (adding a watch face replaces the one there)')
    c.add_argument('--catalog', metavar='FILE|URL',
                   help="wasp-os-apps-VERSION.json from make (default: the one "
                        "published with the watch's firmware)")
    c.add_argument('--quick-ring', action='store_true',
                   help='with add: put the apps on the quick ring')

    c = command('pull', cmd_pull, 'copy a file from the watch')
    c.add_argument('remote')
    c.add_argument('local', nargs='?', help='default: the same name, here')
    c.add_argument('-f', '--force', action='store_true',
                   help='overwrite the local file')

    c = command('gallery', cmd_gallery, 'show, add or remove images in the gallery app')
    gallery = c.add_subparsers(dest='action', metavar='ACTION')
    c.set_defaults(action='list')
    gallery.add_parser('list', help='show the images (the default)', parents=[common])
    a = gallery.add_parser('add', help='add an image, or replace the one with that name',
                           description='Add an image: cropped to fill the 240x240 '
                                       'screen, or scaled to fit with --fit. Any '
                                       'format Pillow reads will do.',
                           parents=[common])
    a.add_argument('image')
    a.add_argument('name', nargs='?', help='default: from the file name')
    a.add_argument('--fit', action='store_true',
                   help='show all of it, with black bars, instead of cropping')
    a = gallery.add_parser('remove', help='remove an image',
                           description='Remove an image.', parents=[common])
    a.add_argument('name')

    command('console', cmd_console, 'open a MicroPython prompt on the watch')

    c = command('reset', cmd_reset, 'reboot the watch')
    c.add_argument('--bootloader', action='store_true',
                   help='into the bootloader, ready for an update')

    c = command('dafit', cmd_dafit,
                "install atc1441's bootloader over the stock Da Fit firmware")
    c.add_argument('file', help='DaFitBootloader23Hacked.bin')

    c = command('ota', cmd_ota, 'update the firmware from a DFU zip, such '
                'as wasp-os-<board>-<version>.zip')
    c.add_argument('file')
    c.add_argument('--force', action='store_true',
                   help='send a package built for another board')
    c.add_argument('--wipe', action='store_true',
                   help='wipe /flash first: needed to go back to a build from '
                        'before November 2026, which cannot read the current '
                        'filesystem')

    command('wipe', cmd_wipe,
            'wipe /flash and restart; the watch formats it afresh')

    c = command('update', cmd_update,
                'update the firmware to the latest published build, or '
                'install it on a watch in wasp-bootloader or running '
                'InfiniTime')
    c.add_argument('--check', action='store_true',
                   help="only show what's new, don't update")
    c.add_argument('-y', '--yes', action='store_true',
                   help="don't ask before updating")
    c.add_argument('--force', action='store_true',
                   help='install the latest build even if it is not newer')
    c.add_argument('--board', choices=sorted(set(watch.BOARDS.values())),
                   help='the board, if the watch cannot say (default: ask it)')
    c.add_argument('--url', default=releases.URL,
                   help=f'where the builds are listed (default: {releases.URL})')
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    # update fills in args.device itself; remember what the user said
    args.named = args.device
    logging.basicConfig(format='wasptool: %(message)s',
                        level=logging.DEBUG if args.verbose else logging.INFO)
    if not args.verbose:
        # bleak logs its own retries and backend details at INFO
        logging.getLogger('bleak').setLevel(logging.WARNING)
    try:
        sys.exit(asyncio.run(args.func(args)) or 0)
    except KeyboardInterrupt:
        sys.exit(130)
    except (ble.NotFound, ConnectionError, TimeoutError, IOError,
            BleakError, dfu.DfuError, dafit.DafitError, ReplError,
            watch.NotAvailable, image.ImageError,
            releases.ReleaseError) as e:
        print(f'wasptool: {e}', file=sys.stderr)
        sys.exit(1)
