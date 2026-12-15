# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2020 Daniel Thompson

"""Sitronix ST7789 display driver
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. note::

    Although the ST7789 supports a variety of communication protocols currently
    this driver only has support for SPI interfaces. However it is structured
    such that other serial protocols can easily be added.
"""

import micropython

from micropython import const
from time import sleep_ms

# register definitions
_SWRESET            = const(0x01)
_SLPIN              = const(0x10)
_SLPOUT             = const(0x11)
_NORON              = const(0x13)
_INVOFF             = const(0x20)
_INVON              = const(0x21)
_DISPOFF            = const(0x28)
_DISPON             = const(0x29)
_CASET              = const(0x2a)
_RASET              = const(0x2b)
_RAMWR              = const(0x2c)
_COLMOD             = const(0x3a)
_RDDPM              = const(0x0a)
_RDDCOLMOD          = const(0x0c)
_MADCTL             = const(0x36)

class ST7789(object):
    """Sitronix ST7789 display driver

    .. automethod:: __init__
    """
    def __init__(self, width, height):
        """Configure the size of the display.

        :param int width: Display width, in pixels
        :param int height: Display height in pixels
        """
        self.width = width
        self.height = height
        self.linebuffer = memoryview(bytearray(2 * width))
        self.window = bytearray(4)
        self.init_display()

    def init_display(self):
        """Reset and initialize the display."""
        self.reset()

        # Configure the panel before it leaves sleep mode: the ST7789P3, in
        # PineTimes since 2026, can come up rotated if SLPOUT comes first
        for cmd in (
            (_COLMOD,   b'\x05'), # MCU will send 16-bit RGB565
            (_MADCTL,   b'\x00'), # Left to right, top to bottom
            #(_INVOFF,   None), # Results in odd palette
            (_INVON,   None),
            (_NORON,   None),
        ):
            self.write_cmd(cmd[0])
            if cmd[1]:
                self.write_data(cmd[1])
        self.write_cmd(_SLPOUT)
        sleep_ms(10)
        self.fill(0)
        self.write_cmd(_DISPON)

        # From the point we sent the SLPOUT there must be a
        # 120ms gap before any subsequent SLPIN. In most cases
        # (i.e. when the SPI baud rate is slower than 8M then
        # that time already elapsed as we zeroed the RAM).
        #sleep_ms(125)

    def poweroff(self):
        """Put the display into sleep mode."""
        self.write_cmd(_SLPIN)
        sleep_ms(125)

    def poweron(self):
        """Wake the display and leave sleep mode."""
        self.write_cmd(_SLPOUT)
        sleep_ms(125)

    def lost_setup(self):
        """Tell whether the controller has lost its setup.

        :returns: True if the display must be initialized again.
        """
        return False

    def invert(self, invert):
        """Invert the display.

        :param bool invert: True to invert the display, False for normal mode.
        """
        if invert:
            self.write_cmd(_INVON)
        else:
            self.write_cmd(_INVOFF)

    def mute(self, mute):
        """Mute the display.

        When muted the display will be entirely black.

        :param bool mute: True to mute the display, False for normal mode.
        """
        if mute:
            self.write_cmd(_DISPOFF)
        else:
            self.write_cmd(_DISPON)

    @micropython.native
    def set_window(self, x, y, width, height):
        """Set the clipping rectangle.

        All writes to the display will be wrapped at the edges of the rectangle.

        :param x:  X coordinate of the left-most pixels of the rectangle
        :param y:  Y coordinate of the top-most pixels of the rectangle
        :param w:  Width of the rectangle, defaults to None (which means select
                   the right-most pixel of the display)
        :param h:  Height of the rectangle, defaults to None (which means select
                   the bottom-most pixel of the display)
        """
        write_cmd = self.write_cmd
        window = self.window
        write_data = self.write_data

        xp = x + width - 1
        yp = y + height - 1

        write_cmd(_CASET)
        window[0] = x >> 8
        window[1] = x & 0xff
        window[2] = xp >> 8
        window[3] = xp & 0xff
        write_data(window)

        write_cmd(_RASET)
        window[0] = y >> 8
        window[1] = y & 0xff
        window[2] = yp >> 8
        window[3] = yp & 0xff
        write_data(window)

        write_cmd(_RAMWR)

    def rawblit(self, buf, x, y, width, height):
        """Blit raw pixels to the display.

        :param buf: Pixel buffer
        :param x:  X coordinate of the left-most pixels of the rectangle
        :param y:  Y coordinate of the top-most pixels of the rectangle
        :param w:  Width of the rectangle, defaults to None (which means select
                   the right-most pixel of the display)
        :param h:  Height of the rectangle, defaults to None (which means select
                   the bottom-most pixel of the display)
        """
        self.set_window(x, y, width, height)
        self.write_data(buf)

    def fill(self, bg, x=0, y=0, w=None, h=None):
        """Draw a solid colour rectangle.

        If no arguments a provided the whole display will be filled with
        the background colour (typically black).

        :param bg: Background colour (in RGB565 format)
        :param x:  X coordinate of the left-most pixels of the rectangle
        :param y:  Y coordinate of the top-most pixels of the rectangle
        :param w:  Width of the rectangle, defaults to None (which means select
                   the right-most pixel of the display)
        :param h:  Height of the rectangle, defaults to None (which means select
                   the bottom-most pixel of the display)
        """
        if not w:
            w = self.width - x
        if not h:
            h = self.height - y
        self.set_window(x, y, w, h)

        # Populate the line buffer
        buf = self.linebuffer[0:2*w]
        for xi in range(0, 2*w, 2):
            buf[xi] = bg >> 8
            buf[xi+1] = bg & 0xff

        # Do the fill
        for yi in range(h):
            self.write_data(buf)

class ST7789_SPI(ST7789):
    """
    .. method:: quick_write(buf)

        Send data to the display as part of an optimized write sequence.

        :param bytes-like buf: Data, must be in a form that can be directly
                               consumed by the SPI bus.
    """
    def __init__(self, width, height, spi, cs, dc, res=None, rate=8000000,
                 sck=None, sda=None):
        """Configure the display.

        :param int width: Width of the display
        :param int height: Height of the display
        :param machine.SPI spi: SPI controller
        :param machine.Pin cs: Pin (or signal) to use as the chip select
        :param machine.Pin dc: Pin (or signal) to use to switch between data
                               and command mode.
        :param machine.Pin res: Pin (or signal) to, optionally, use to reset
                                the display.
        :param int rate: SPI bus frequency
        :param machine.Pin sck: SPI clock pin, to read the display
        :param machine.Pin sda: SPI data (MOSI) pin, to read the display
        """
        self.quick_write = spi.write
        self.cs = cs.value
        self.dc = dc.value
        self.res = res
        self.rate = rate
        self.cmd = bytearray(1)
        self.spi = spi
        self.sck = sck
        self.sda = sda

        #spi.init(baudrate=self.rate, polarity=1, phase=1)
        cs.init(cs.OUT, value=1)
        dc.init(dc.OUT, value=0)
        if res:
            res.init(res.OUT, value=0)

        super().__init__(width, height)

        # Just set up, so a panel that cannot answer on the data line
        # shows here: then never read it
        if sck and self.lost_setup():
            self.sck = None

    def reset(self):
        """Reset the display.

        Uses the hardware reset pin if there is one, otherwise it will issue
        a software reset command.
        """
        if self.res:
            self.res(0)
            sleep_ms(10)
            self.res(1)
        else:
            self.write_cmd(_SWRESET)
        sleep_ms(125)

    def _read(self, cmd):
        """Read one byte from the display.

        The display answers on the data line, so the SPI controller is
        released and the bus is driven by hand.
        """
        spi = self.spi
        sck = self.sck
        sda = self.sda
        spi.deinit()
        sck.init(sck.OUT, value=1)
        sda.init(sda.OUT, value=0)
        self.dc(0)
        self.cs(0)
        for i in range(7, -1, -1):
            sck(0)
            sda((cmd >> i) & 1)
            sck(1)
        self.dc(1)
        sda.init(sda.IN)
        v = 0
        for i in range(8):
            sck(0)
            sck(1)
            v = (v << 1) | sda()
        self.cs(1)
        spi.init(polarity=1, phase=1, baudrate=self.rate)
        return v

    def lost_setup(self):
        """Tell whether the controller has lost its setup.

        A controller that reset itself, for instance after a supply dip,
        has the wrong pixel format and is asleep with the display off.

        :returns: True if the display must be initialized again.
        """
        if not self.sck:
            return False
        return self._read(_RDDCOLMOD) != 0x05 or \
               self._read(_RDDPM) & 0x14 != 0x14

    @micropython.native
    def write_cmd(self, cmd):
        """Send a command opcode to the display.

        :param sequence cmd: Command, will be automatically converted so it can
                             be issued to the SPI bus.
        """
        dc = self.dc
        cs = self.cs
        c = self.cmd

        dc(0)
        cs(0)
        c[0] = cmd
        self.quick_write(c)
        cs(1)
        dc(1)

    @micropython.native
    def write_data(self, buf):
        """Send data to the display.

        :param bytearray buf: Data, must be in a form that can be directly
                              consumed by the SPI bus.
        """
        cs = self.cs
        cs(0)
        self.quick_write(buf)
        cs(1)

    def quick_start(self):
        """Prepare for an optimized write sequence.

        Optimized write sequences allow applications to produce data in chunks
        without having any overhead managing the chip select.
        """
        self.cs(0)

    def quick_end(self):
        """Complete an optimized write sequence."""
        self.cs(1)
