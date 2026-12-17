# SPDX-License-Identifier: LGPL-3.0-or-later
import pytest

from wasptool import dafit


def test_crc16():
    # atc1441's example
    assert dafit.crc16(bytes((1, 2, 3))) == 0x661b
    assert dafit.crc16(b'') == 0xfeea


def test_command_and_frame():
    assert dafit.command(dafit.DFU_MODE, (0x10000).to_bytes(4, 'big')) == \
        bytes.fromhex('feea100963 00010000')
    assert dafit.command(dafit.DFU_MODE, bytes(4)) == bytes.fromhex('feea10096300000000')
    assert dafit.frame(bytes((1, 2, 3))) == bytes.fromhex('fe661b03010203')
    block = bytes(range(256))
    f = dafit.frame(block)
    assert f[0] == 0xfe and f[3] == 0 and f[4:] == block


def test_padded():
    assert len(dafit.padded(b'x')) == dafit.MIN_SIZE
    assert dafit.padded(b'x')[1:] == b'\xff' * (dafit.MIN_SIZE - 1)
    big = b'\0' * dafit.MAX_SIZE
    assert dafit.padded(big) == big
    with pytest.raises(dafit.DafitError):
        dafit.padded(big + b'\0')


def test_status_events():
    s = dafit.Status()
    s.feed(bytes.fromhex('feea1007630000'))
    s.feed(bytes.fromhex('feea100763'))        # split over two notifications
    s.feed(bytes.fromhex('0102'))
    s.feed(bytes.fromhex('feea100963ffff661b'))
    s.feed(bytes.fromhex('feea100a99000000ff00'))   # something else: ignored
    events = []
    while not s.events.empty():
        events.append(s.events.get_nowait())
    assert events == [('block', 0), ('block', 0x102), ('done', 0x661b)]


def test_matches_any_case():
    import types
    from wasptool import dafit
    device = types.SimpleNamespace(address='c7:00:00:00:00:01', name='Colmi P8')
    adv = types.SimpleNamespace(local_name=None, service_uuids=[])
    assert dafit.matches(device, adv, 'Colmi P8')
    assert dafit.matches(device, adv, 'C7:00:00:00:00:01')
    assert not dafit.matches(device, adv, 'P8')
