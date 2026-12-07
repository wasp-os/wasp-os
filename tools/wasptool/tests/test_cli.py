# SPDX-License-Identifier: LGPL-3.0-or-later

import argparse

import pytest

from wasptool import cli


@pytest.mark.parametrize('text, mask', (
    ('once', 0), ('daily', 0x7f), ('Weekdays', 0x1f), ('weekends', 0x60),
    ('mon,wed', 0x05), ('su', 0x40), ('tue,thu,sat', 0x2a),
))
def test_days(text, mask):
    assert cli.parse_days(text) == mask


@pytest.mark.parametrize('text', ('t', 'tu,x', 'someday', ''))
def test_bad_days(text):
    with pytest.raises(argparse.ArgumentTypeError):
        cli.parse_days(text)


@pytest.mark.parametrize('mask, text', (
    (0x80, 'once'), (0x9f, 'weekdays'), (0x05, 'Mon,Wed'), (0x7f, 'daily'),
))
def test_format_days(mask, text):
    assert cli.format_days(mask) == text


@pytest.mark.parametrize('text', ('7', '24:00', '7:60', 'x:30'))
def test_bad_time(text):
    with pytest.raises(argparse.ArgumentTypeError):
        cli.parse_time(text)


def test_face_names():
    assert cli._face_key('pixel_clock') == cli._face_key('PixelClock')


@pytest.mark.parametrize('hang, label, text', (
    ((0x1000, 0x2001, 0, 7000), 'Last hang',
     'pc 0x1000, lr 0x2001, a fatal error, 7000 ms after the last alive()'),
    ((0x1000, 0x2001, 0x1000000, 5200), 'Last hang',
     'pc 0x1000, lr 0x2001, not in an interrupt, 5200 ms after the last alive()'),
    ((0x1000, 0x2001, 0x1000011, 5200, 0), 'Last hang',
     'pc 0x1000, lr 0x2001, in exception 17, 5200 ms after the last alive()'),
    ((0x1000, 0x2001, 0x1000000, 5200, 1), 'Last reset',
     'long press on the button'),
))
def test_describe_hang(hang, label, text):
    assert cli.describe_hang(hang) == (label, text)


class _Stream:
    name, address = 'mpus', 'DD:ED:1A:F1:F1:7A'


@pytest.fixture
def update(monkeypatch):
    """Run "wasptool update" against a fake watch and fake releases."""
    import contextlib
    import types
    from test_releases import MANIFEST, FIRMWARE
    from wasptool import releases, watch

    @contextlib.asynccontextmanager
    async def session(args, resume=True):
        yield types.SimpleNamespace(stream=_Stream)
    flashed = []

    async def ota(args, package):
        flashed.append((args.device, package.read()))
    monkeypatch.setattr(cli, 'session', session)
    monkeypatch.setattr(cli, '_ota', ota)
    monkeypatch.setattr(releases, 'fetch', lambda url: dict(MANIFEST, url=url))
    monkeypatch.setattr(releases, 'download', lambda m, r, board, role='firmware': FIRMWARE)

    async def board(repl):
        return 'pinetime'
    monkeypatch.setattr(watch, 'board', board)

    def run(on_watch, *argv):
        async def version(repl):
            return on_watch
        monkeypatch.setattr(watch, 'version', version)
        with pytest.raises(SystemExit) as e:
            cli.main(['update', *argv])
        return e.value.code, flashed
    return run


def test_update(update, capsys):
    code, flashed = update('0.4-200-gaaaaaaa', '--yes')
    out = capsys.readouterr().out
    assert code == 0
    assert flashed[0][0] == _Stream.address and flashed[0][1].startswith(b'firm')
    # The notes of both newer builds, not of the one on the watch
    assert '- 0.4-250-gccccccc' in out and '- 0.4-247-gbbbbbbb' in out
    assert '- 0.4-200-gaaaaaaa' not in out


@pytest.mark.parametrize('on_watch, says', (
    ('0.4-250-gccccccc', 'up to date'),
    ('0.4-300-gddddddd', 'newer build'),
))
def test_update_nothing_to_do(update, capsys, on_watch, says):
    code, flashed = update(on_watch, '--yes')
    assert code == 0 and not flashed
    assert says in capsys.readouterr().out


def test_update_check_and_force(update):
    assert update('0.4-200-gaaaaaaa', '--check')[1] == []
    assert len(update('0.4-250-gccccccc', '--yes', '--force')[1]) == 1


def test_update_asks(update, monkeypatch):
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda q: 'n')
    code, flashed = update('0.4-200-gaaaaaaa')
    assert code == 1 and not flashed
    # Without a terminal to ask on, it needs --yes
    monkeypatch.setattr('sys.stdin.isatty', lambda: False)
    assert update('0.4-200-gaaaaaaa')[0] == 1


@pytest.fixture
def steps(monkeypatch):
    """Run a command against a fake session, recording the watch calls.

    steps.target is what the fake bootloader claims to be, and
    steps.image the image read from any package."""
    import contextlib
    import types
    from wasptool import dfu, watch

    log = []
    fake = types.SimpleNamespace(target='bootloader',
                                 image=b'\x00\x00\x01\x20\x2d\x06\x05\x00',
                                 board='pinetime', tag=None, pkg_mode=4)

    async def board(repl):
        return fake.board

    @contextlib.asynccontextmanager
    async def session(args, resume=True):
        yield types.SimpleNamespace(stream=_Stream)

    async def wipe(repl):
        log.append('wipe')

    async def reset(repl, bootloader=False):
        log.append('bootloader' if bootloader else 'reset')

    class Updater:
        def __init__(self, address, image, init, progress, mode=4, sd_size=0, bl_size=0):
            fake.mode = mode
        async def connect(self, retries, timeout):
            self.target = fake.target
        async def run(self):
            log.append('dfu')
        async def close(self):
            pass
    monkeypatch.setattr(cli, 'session', session)
    monkeypatch.setattr(watch, 'wipe', wipe)
    monkeypatch.setattr(watch, 'reset', reset)
    monkeypatch.setattr(watch, 'board', board)
    monkeypatch.setattr(dfu, 'read_package', lambda package: (fake.image, b''))
    monkeypatch.setattr(dfu, 'package_tag', lambda package: fake.tag)
    monkeypatch.setattr(dfu, 'package_mode', lambda package: (fake.pkg_mode, 0, 0))
    monkeypatch.setattr(dfu, 'Updater', Updater)
    monkeypatch.setattr(cli.asyncio, 'sleep', _no_sleep)

    def run(*argv):
        with pytest.raises(SystemExit) as e:
            cli.main(list(argv))
        return e.value.code, log
    run.fake = fake
    return run


async def _no_sleep(secs):
    pass


def test_wipe_then_reset(steps):
    assert steps('wipe') == (0, ['wipe', 'reset'])


def test_ota_wipes_before_the_bootloader(steps):
    assert steps('ota', 'x.zip') == (0, ['bootloader', 'dfu'])


def test_ota_with_wipe(steps):
    assert steps('ota', '--wipe', 'x.zip') == (0, ['wipe', 'bootloader', 'dfu'])


def test_ota_refuses_the_wrong_image(steps, capsys):
    from wasptool import dfu
    steps.fake.target = 'infinitime'
    assert steps('ota', 'micropython.zip') == (1, ['bootloader'])
    assert 'reloader-mcuboot.zip' in capsys.readouterr().err
    steps.fake.image = dfu.MCUBOOT_MAGIC + b'\0' * 28
    assert steps('ota', 'reloader-mcuboot.zip') == (0, ['bootloader', 'bootloader', 'dfu'])
    assert 'wasp-bootloader over InfiniTime' in capsys.readouterr().err
    steps.fake.target = 'bootloader'
    assert steps('ota', 'reloader-mcuboot.zip')[0] == 1
    # Named explicitly, the watch gets what it is given
    assert steps('ota', '-d', 'PINE DFU', 'reloader-mcuboot.zip')[0] == 0


def test_ota_checks_the_board(steps, capsys):
    steps.fake.tag = {'board': 'p8', 'version': '0.4-280-gabcdef0'}
    assert steps('ota', 'micropython.zip') == (1, [])
    assert 'for the p8, but the watch is a pinetime' in capsys.readouterr().err
    assert steps('ota', '--force', 'micropython.zip') == (0, ['bootloader', 'dfu'])
    # The right board, an untagged package, and a watch of unknown board all go
    steps.fake.tag = {'board': 'pinetime', 'version': '0.4-280-gabcdef0'}
    assert steps('ota', 'micropython.zip')[0] == 0
    steps.fake.tag = None
    assert steps('ota', 'micropython.zip')[0] == 0
    steps.fake.tag = {'board': 'p8', 'version': '0.4-280-gabcdef0'}
    steps.fake.board = None
    assert steps('ota', 'micropython.zip')[0] == 0


def test_board_names():
    from wasptool import watch
    assert watch.board_of('Pine64 PineTime with NRF52832') == 'pinetime'
    assert watch.board_of('COLMI P8 with NRF52832') == 'p8'
    assert watch.board_of('COLMI P8b with NRF52832') == 'p8b'
    assert watch.board_of('Simulator') is None


def test_ota_sd_bl_package(steps, capsys):
    from wasptool import dfu
    steps.fake.pkg_mode = dfu.SD_BL
    # To atc1441's bootloader and to wasp-bootloader it goes
    for target in ('atc', 'bootloader'):
        steps.fake.target = target
        assert steps('ota', 'bootloader-daflasher.zip')[0] == 0
        assert steps.fake.mode == dfu.SD_BL
    # Not to InfiniTime
    steps.fake.target = 'infinitime'
    assert steps('ota', 'bootloader-daflasher.zip')[0] == 1
    assert 'reloader-mcuboot.zip' in capsys.readouterr().err


def test_dafit_command_is_there():
    with pytest.raises(SystemExit) as e:
        cli.main(['dafit'])
    assert e.value.code == 2


def test_update_for_another_board(update, capsys):
    # Only one build lists the P8, so that is the one it offers
    code, flashed = update('0.4-200-gaaaaaaa', '--yes', '--board', 'p8')
    out = capsys.readouterr().out
    assert code == 0 and len(flashed) == 1
    assert 'is a p8' in out and '- 0.4-250-gccccccc' in out
    assert '- 0.4-247-gbbbbbbb' not in out
    # No build at all for the P8b
    code, flashed = update('0.4-200-gaaaaaaa', '--yes', '--board', 'p8b')
    assert code == 1
