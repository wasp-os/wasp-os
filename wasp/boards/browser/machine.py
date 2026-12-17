# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""The parts of machine that wasp-os uses, for the browser simulator.

The display is emulated at the SPI level, like the SDL simulator does:
the real ST7789 driver writes to SPI 0, and the page (sim.js) decodes the
commands and pixels onto a canvas. The touch controller is emulated at the
I2C level: the page reports touches through touch() below.
"""

import js
import time
import uctypes


class Pin:
    IN = 'IN'
    OUT = 'OUT'
    IRQ_FALLING = 'IRQ_FALLING'
    IRQ_RISING = 'IRQ_RISING'

    pins = {}

    def __init__(self, id, mode=None, value=None, pull=None):
        self._id = id
        self._value = 0 if value is None else value
        self._handler = None
        self.pins[id] = self

    def init(self, mode=None, value=None, pull=None):
        if value is not None:
            self._value = value

    def irq(self, trigger=None, handler=None):
        self._handler = handler

    def raise_irq(self):
        # Like a real pin, ignore the interrupt until a handler is set
        if self._handler:
            self._handler(self)

    def value(self, v=None):
        if v is None:
            return self._value
        self._value = 1 if v else 0

    def on(self):
        self._value = 1

    def off(self):
        self._value = 0

    def __call__(self, v=None):
        return self.value(v)


class Signal:
    def __init__(self, pin, invert=False):
        self._pin = pin
        self._invert = invert

    def value(self, v=None):
        if v is None:
            return self._pin.value() ^ self._invert
        self._pin.value(bool(v) ^ self._invert)


class SPI:
    def __init__(self, id):
        self._id = id

    def init(self, *args, **kwargs):
        pass

    def deinit(self):
        pass

    def write(self, buf):
        if self._id == 0:
            # Commands go with D/C low, their parameters and pixels high.
            # The page reads the bytes straight from the WebAssembly memory.
            js.waspDisplay.write(Pin.pins['DISP_DC'].value(),
                                 uctypes.addressof(buf), len(buf))


class _Touch:
    """The CST816S registers, as the page sets them for a touch."""

    def __init__(self):
        self.regs = bytearray(64)
        self._have_data = False

    def readfrom_mem_into(self, addr, reg, dbuf):
        if not self._have_data:
            raise OSError(19)
        dbuf[:] = self.regs[reg:len(dbuf) + reg]
        self._have_data = False

    def writeto_mem(self, addr, reg, buf):
        if reg != 0xa5:
            # Only the sleep command is expected
            raise OSError(19)

    def report(self, gesture, x, y):
        # A whole gesture at once, then the release, which the driver needs
        # to rearm itself for the next one
        regs = self.regs
        regs[1] = gesture
        regs[2] = 1
        regs[4] = x
        regs[6] = y
        self._have_data = True
        Pin.pins['TP_INT'].raise_irq()
        regs[1] = 0
        regs[2] = 0
        self._have_data = True
        Pin.pins['TP_INT'].raise_irq()


_touch = _Touch()


def touch(gesture, x, y):
    """Report a touch: a CST816S gesture code at (x, y)."""
    _touch.report(gesture, x, y)


class I2C:
    def __init__(self, id, scl=None, sda=None):
        self._id = id

    def readfrom_mem_into(self, addr, reg, dbuf):
        if self._id != 0:
            raise OSError(19)
        _touch.readfrom_mem_into(addr, reg, dbuf)

    def writeto_mem(self, addr, reg, buf):
        if self._id != 0:
            raise OSError(19)
        _touch.writeto_mem(addr, reg, buf)


class PWM:
    """The vibration motor: the page shakes the watch while it runs."""

    def __init__(self, pin, freq=1000, duty=0, invert=False):
        self._duty = duty

    def init(self):
        pass

    def deinit(self):
        js.waspMotor(0)

    def duty(self, d):
        self._duty = d
        js.waspMotor(d)


class Timer:
    """The nRF timer: counts microseconds, and wraps at the period."""

    def __init__(self, id, period=8000000):
        self._period = period
        self._start = None

    def start(self):
        self._start = time.ticks_us()

    def stop(self):
        self._start = None

    def time(self):
        if self._start is None:
            return 0
        return time.ticks_diff(time.ticks_us(), self._start) % self._period


class ADC:
    def __init__(self, pin, **kwargs):
        pass

    def read_u16(self):
        return 0


# The watch's RAM that survives a restart: nothing does in the browser
mem32 = {}


def lightsleep(ms=None):
    pass


def deepsleep(ms=None):
    pass


def reset():
    js.location.reload()
