# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""The watch, in a browser: MicroPython's WebAssembly port drives a canvas.

The display, touch panel and motor use the real drivers on emulated buses
(see machine.py). The other hardware is simulated, much as the SDL
simulator does it.
"""

import js
import math
import os
import sys
import time

import draw565

from machine import I2C
from machine import Pin
from machine import SPI

from drivers.cst816s import CST816S
from drivers.st7789 import ST7789_SPI
from drivers.vibrator import Vibrator


# The WebAssembly port's os has no uname(), which wasp-os uses to tell the
# boards apart: give it one, saying where it runs
if not hasattr(os, 'uname'):
    class _Uname:
        sysname = 'wasp-os'
        nodename = 'browser'
        release = '.'.join(str(n) for n in sys.implementation.version[:3])
        version = sys.version
        machine = 'Web browser with WebAssembly'

    os.uname = lambda: _Uname


def nop():
    pass
schedule = nop


def print_exception(e):
    sys.print_exception(e)


class Accelerometer:
    """A step counter that has counted a morning's walking already.

    The page has a button to take a step (main.step()).
    """

    def __init__(self):
        self._steps = 4321

    def reset(self):
        pass

    def resume(self, day):
        return None

    def step(self):
        self._steps += 1

    @property
    def steps(self):
        return self._steps

    @steps.setter
    def steps(self, value):
        self._steps = value

    def suspend(self):
        pass

    def accel_xyz(self):
        return (0, 0, 0)


class Backlight:
    def __init__(self, level=1):
        self.set(level)

    def set(self, level):
        self.level = level
        js.waspBacklight(level)


class Battery:
    """A battery at the voltage that the page sets, on its charger or not."""

    def __init__(self):
        self.mv = 3900
        self.powered = False

    def charging(self):
        return self.powered and self.mv < 4150

    def power(self):
        return self.powered

    def voltage_mv(self):
        return self.mv

    def level(self):
        return min(100, max(0, (self.mv - 3500) * 100 // 700))


class HRS:
    """A pulse of 66 bpm, as the heart rate sensor sees it."""

    def __init__(self):
        self._t = 0

    def enable(self):
        self._t = 0

    def disable(self):
        pass

    def read_hrs(self):
        # Sampled at 8 Hz, by the Heart app
        self._t += 1
        return int(9000 + 40 * math.sin(2 * math.pi * 66 / 60 * self._t / 8))

    def read_als(self):
        return 100


class RTC:
    """The browser's clock, in its local time zone."""

    def __init__(self):
        self._epoch = time.time()
        self._lasttime = 0
        self._offset = 0

    def update(self):
        now = int(time.time())
        if now == self._lasttime:
            return False
        self._lasttime = now
        return True

    def set_localtime(self, t):
        pass

    def get_localtime(self):
        # MicroPython's localtime() is UTC here
        offset = -js.Date.new().getTimezoneOffset() * 60
        return time.localtime(int(time.time()) + offset)[:8]

    def get_time(self):
        now = self.get_localtime()
        return (now[3], now[4], now[5])

    def time(self):
        return time.time()

    @property
    def uptime(self):
        return time.time() - self._epoch

    def get_uptime_ms(self):
        return int(self.uptime * 1000)


backlight = Backlight()
spi = SPI(0)
display = ST7789_SPI(240, 240, spi,
                     cs=Pin('DISP_CS', Pin.OUT),
                     dc=Pin('DISP_DC', Pin.OUT),
                     res=Pin('DISP_RST', Pin.OUT))
drawable = draw565.Draw565(display)

accel = Accelerometer()
battery = Battery()
button = Pin('BUTTON', Pin.IN)
hrs = HRS()
rtc = RTC()
touch = CST816S(I2C(0), Pin('TP_INT', Pin.IN), Pin('TP_RST', Pin.OUT))
vibrator = Vibrator(Pin('MOTOR', Pin.OUT, value=1), active_low=True)

_bluetooth = True


# The watchdog, as waspnrf has it on the PineTime. The system manager
# calls alive() on every tick. When that stops for WDT_GRACE_MS the
# watchdog interrupts whatever Python code is stuck with a Hang exception,
# which the manager's loop turns into the crash screen, with the traceback
# of the stuck code behind it; and when the manager is still silent at
# WDT_RESET_MS, it was stuck somewhere no exception reaches, so the
# watchdog resets the watch, keeping a report of the hang for the About
# app. Here the page ticks the manager (main.tick()), so the page's tick
# runs watchdog() too; hang() is the page's button to stop the manager in
# either way; and the reset is a reload of the page, with the hang report
# kept by the page across it.
WDT_GRACE_MS = 5000
WDT_RESET_MS = 10000

# False, or how the manager is stuck: 'python' (code the watchdog can
# interrupt) or 'hard' (it cannot)
hung = False
_last_alive = 0
# As on the watch, the watchdog only starts to count once the manager has
# called alive() for the first time: booting takes as long as it takes
_armed = False


class Hang(Exception):
    """Raised into code that has kept the system manager from running."""
    pass


def alive():
    global _last_alive, _armed
    _last_alive = time.ticks_ms()
    _armed = True


def hang(hard=False):
    """Stop the system manager, as a hung application would."""
    global hung
    hung = 'hard' if hard else 'python'


def watchdog():
    """What the watchdog does about a silent manager. Called on every tick."""
    global hung, _last_alive
    if not _armed:
        return
    since = time.ticks_diff(time.ticks_ms(), _last_alive)
    if since <= WDT_GRACE_MS:
        return
    if hung == 'python':
        # The exception unwinds the stuck code; the manager runs again
        # and the grace period starts afresh
        hung = False
        _last_alive = time.ticks_ms()
        raise Hang('the system manager was silent for {} ms'.format(since))
    if since > WDT_RESET_MS:
        # No program counter to record here: pc and lr are 0, the xPSR
        # says thread mode, as on the watch
        js.waspReset(0, 0, 0x01000000, since, button.value())


def _hang_report():
    """watch.last_hang: the report the page kept from before the reset."""
    try:
        report = js.waspLastHang()
    except AttributeError:
        return None
    if not report:
        return None
    pc, lr, xpsr, ms, pressed = (int(n) for n in report.split(','))
    return (pc, lr, xpsr, ms, bool(pressed))


last_hang = _hang_report()


def bluetooth(on=None):
    global _bluetooth
    if on is not None:
        _bluetooth = bool(on)
    return _bluetooth


def connected():
    return False


def power_off():
    """Switch off, as for an empty battery, until the page charges it."""
    backlight.set(0)
    display.poweroff()
    js.waspPowerOff()


# Free memory is not the watch's
free = 0
