import draw565
import fonts
import pytest
import wasp
import widgets

@pytest.fixture
def draw():
    """Provide a RGB565 drawing surface.

    Currently most of the draw565 functions will not work since we haven't
    mocked up the display. This limits the testing that we can perform.
    """
    d = draw565.Draw565(None)

    return d

def test_lighten(draw):
    assert draw.lighten(0b00000_000000_00000         ) == 0b00001_000010_00001
    assert draw.lighten(0b00000_000000_00000, 0b00001) == 0b00001_000010_00001
    assert draw.lighten(0b00000_000000_00000, 0b00100) == 0b00100_001000_00100

    assert draw.lighten(0b10000_100000_10000, 0b10000) == 0b11111_111111_11111
    assert draw.lighten(0b11110_111100_11110, 0b00001) == 0b11111_111110_11111
    assert draw.lighten(0b11110_111101_11110, 0b00001) == 0b11111_111111_11111

    assert draw.lighten(0b11111_111111_11111, 0b00001) == 0b11111_111111_11111

    assert draw.lighten(0b10000_010000_01000, 0b10000) == 0b11111_110000_11000
    assert draw.lighten(0b01000_100000_01000, 0b10000) == 0b11000_111111_11000
    assert draw.lighten(0b01000_010000_10000, 0b10000) == 0b11000_110000_11111

def test_darken(draw):
    assert draw.darken(0b00001_000010_00001, 0b00001) == 0b00000_000000_00000
    assert draw.darken(0b00010_000100_00010         ) == 0b00001_000010_00001
    assert draw.darken(0b00010_000100_00010, 0b00001) == 0b00001_000010_00001
    assert draw.darken(0b10000_010000_00100, 0b00001) == 0b01111_001110_00011

    assert draw.darken(0b00000_000000_00000, 0b00001) == 0b00000_000000_00000
    assert draw.darken(0b00001_000001_00001, 0b00001) == 0b00000_000000_00000
    assert draw.darken(0b10000_100000_10000, 0b10001) == 0b00000_000000_00000
    assert draw.darken(0b10000_100010_10010, 0b10001) == 0b00000_000000_00001
    assert draw.darken(0b10000_100100_10010, 0b10001) == 0b00000_000010_00001

def test_font_height(draw):
    assert 24 == draw.bounding_box('A')[1]

    draw.set_font(fonts.sans28)
    assert 27 == draw.bounding_box(None)[1]

    draw.set_font(fonts.sans36)
    assert 36 == draw.bounding_box('0')[1]

def test_font_width(draw):
    for f in (fonts.sans24, fonts.sans28, fonts.sans36):
        draw.set_font(f)

        assert 0 == draw.bounding_box('0000')[0] % 4

        if f.max_ch() >= 90:
            assert draw.bounding_box('IIII')[0] < draw.bounding_box('WWWW')[0]

@pytest.mark.parametrize("input,expected", (
    ('abc', [0, 3]),
    ('one.two', [0, 7]),
    ('one two', [0, 7]),
    ('one two three', [0, 13]),
    ('abcdefghijklmnopqrstuvwxyz', [0, 17, 26]),
    ('abcdefghijklm nopqrstuvwxyz', [0, 14, 27]),
    ('abcde fghij klmno pqrst uvwxyz', [0, 18, 30]),

))
def test_wrap(draw, input, expected):
    assert draw.wrap(input, 240) == expected

def test_plain_symbols(draw):
    # Drawn as the ASCII character, not as the question mark
    assert draw.bounding_box('Café €5') == draw.bounding_box('Cafe E5')
    assert draw.bounding_box('“Ça” – ok') == draw.bounding_box('"Ca" - ok')
    assert draw.bounding_box('Ünïcödé') != draw.bounding_box('???????')
    # The positions are those of the original string
    text = 'Één twee drie vier vijf zes zeven acht'
    assert draw.wrap(text, 240) == draw.wrap('Een' + text[3:], 240)

@pytest.mark.parametrize("secs,expected", (
    (0, '00:00:00'),
    (3723, '01:02:03'),
    (86399, '23:59:59'),
    (86400, '1d 00:00'),
    (3 * 86400 + 4 * 3600 + 5 * 60 + 6, '3d 04:05'),
))
def test_about_uptime(secs, expected):
    import apps.system.about as about
    assert about._uptime(secs) == expected

@pytest.mark.parametrize("hang,expected", (
    (None, 'none'),
    ((0x27a4, 0, 0x61000000, 120, True), 'button'),
    ((0x27a4, 0, 0x61000000, 6200, False), 'pc 27a4 lr 0'),
    ((0x2b1f0, 0x2a0c3, 0x61000000, 5100), 'pc 2b1f0 lr 2a0c3'),
))
def test_about_hang(hang, expected):
    import apps.system.about as about
    assert about._hang(hang) == expected

class FakeDisplay:
    """The little of a display that drawing a string needs: records the
    windows the glyphs are written to."""
    def __init__(self):
        self.linebuffer = bytearray(2 * 240)
        self.windows = []

    def set_window(self, x, y, w, h):
        self.windows.append((x, y, w, h))

    def quick_start(self):
        pass

    def quick_write(self, buf):
        pass

    def quick_end(self):
        pass

@pytest.mark.parametrize('kwargs, left, right', (
    ({}, 20, 20),                               # centred, the default
    ({'justify': 0}, 20, 20),
    ({'justify': 1}, 40, 0),                    # right
    ({'justify': -1}, 0, 40),                   # left
    ({'right': True}, 40, 0),                   # the deprecated spelling
    ({'right': False, 'justify': -1}, 0, 40),   # right=False changes nothing
))
def test_string_justify(draw, monkeypatch, kwargs, left, right):
    """A string drawn with a width is padded with the background on both
    sides, as its justification says, and the glyphs go in between."""
    display = FakeDisplay()
    draw._display = display
    fills = []
    monkeypatch.setattr(draw, 'fill', lambda bg, x, y, w, h: fills.append((x, w)))
    w, h = draw.bounding_box('AB')

    draw.string('AB', 10, 50, width=w + 40, **kwargs)

    assert fills == [(10, left), (10 + left + w, right)]
    assert display.windows[0][0] == 10 + left
    assert display.windows[0][1] == 50

def test_string_without_width(draw, monkeypatch):
    """Without a width nothing is padded, whatever the justification."""
    display = FakeDisplay()
    draw._display = display
    monkeypatch.setattr(draw, 'fill', lambda *args: pytest.fail('filled'))
    draw.string('AB', 10, 50, justify=1)
    assert display.windows[0][0] == 10

def test_notification_bar_update_before_draw():
    """An app may update the status bar before anything has drawn it."""
    widgets.NotificationBar().update()

def test_status_bar_updates_once_a_second(monkeypatch):
    now = [2026, 12, 17, 10, 30, 0, 3, 351]
    monkeypatch.setattr(wasp.watch.rtc, 'get_localtime', lambda: tuple(now))
    bar = widgets.StatusBar()
    bar.draw()
    samples = []
    monkeypatch.setattr(bar._meter, 'update',
                        lambda: samples.append(now[5]) or False)

    bar.update()
    assert not bar.update()
    assert samples == [0]

    now[4:6] = 31, 1
    assert bar.update()
    assert samples == [0, 1]
    now[5] = 2
    assert not bar.update()
