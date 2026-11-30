# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""About
~~~~~~~~

Shows which version of wasp-os is running, together with the board, the
MicroPython and bootloader versions, the uptime and the battery voltage.
Swipe up or down for the SoftDevice, the watch's Bluetooth address, where
the watch last hung (if the watchdog reset it; "button" means a long
press, not a hang) and how much RAM and flash are free. Handy to include
in a bug report.

.. figure:: res/screenshots/AboutApp.png
    :width: 179

The version comes from ``git describe`` when the firmware is built, so a
build made between releases shows how many commits it is past the last
release, and the commit it was built from.
"""

import wasp
import fonts
import gc
import icons
import os
import sys

try:
    from version import VERSION
except ImportError:
    VERSION = 'unknown'

def _uptime(secs):
    """Format seconds as 1d 02:03 or 02:03:04."""
    mins, secs = divmod(secs, 60)
    hours, mins = divmod(mins, 60)
    days, hours = divmod(hours, 24)
    if days:
        return '{}d {:02d}:{:02d}'.format(days, hours, mins)
    return '{:02d}:{:02d}:{:02d}'.format(hours, mins, secs)

def _kb(n):
    return '{} KB'.format(n // 1024)

def _hang(hang):
    """Describe watch.last_hang: None, or (pc, lr, xpsr, since_alive, button)."""
    if not hang:
        return 'none'
    if len(hang) > 4 and hang[4]:
        return 'button'
    return 'pc {:x} lr {:x}'.format(hang[0], hang[1])

class AboutApp():
    """Show the version of wasp-os and some facts about the watch."""
    NAME = 'About'
    ICON = icons.about

    def foreground(self):
        """Activate the application."""
        self._page = 0
        self._scroll = wasp.widgets.ScrollIndicator()
        self._draw()
        wasp.system.request_event(wasp.EventMask.SWIPE_UPDOWN)

    def background(self):
        self._scroll = None
        del self._scroll

    def swipe(self, event):
        """Go to the next page, or the previous one."""
        step = 1 if event[0] == wasp.EventType.UP else -1
        self._page = (self._page + step) % self._pages
        mute = wasp.watch.display.mute
        mute(True)
        self._draw()
        mute(False)

    def _facts(self):
        """The board, and the rows to show as (label, value) pairs."""
        if sys.implementation.name == 'micropython':
            uname = os.uname()
            board = uname.machine.split(' with ')[0]
            python = ('MicroPython', uname.release)
            # The filesystem is mounted at /flash; / is an empty root
            st = os.statvfs('/flash')
            flash = _kb(st[0] * st[4])
            try:
                import waspnrf
                address = waspnrf.ble_address() or '-'
            except (ImportError, OSError):
                address = '-'
        else:
            board = 'Simulator'
            python = ('Python', sys.version.split()[0])
            flash = '-'
            address = '-'

        gc.collect()
        ram = _kb(gc.mem_free()) if hasattr(gc, 'mem_free') else '-'
        mv = wasp.watch.battery.voltage_mv()

        # Such as '0.3.0-39-g357b9a5 s132 6.1.1': the bootloader's version,
        # and the SoftDevice's, which is always s132 on these watches
        bootloader = getattr(wasp.watch, 'bootloader', None)
        bootloader = bootloader.split(' ') if bootloader else ()
        hang = _hang(getattr(wasp.watch, 'last_hang', None))

        return board, (
            python,
            ('Bootloader', bootloader[0] if bootloader else '-'),
            ('Uptime', _uptime(int(wasp.watch.rtc.uptime))),
            ('Battery', '{}.{:02d} V'.format(mv // 1000, mv % 1000 // 10)),
            ('SoftDevice', bootloader[-1] if len(bootloader) > 1 else '-'),
            ('Bluetooth', address),
            ('Last hang', hang),
            ('RAM free', ram),
            ('Flash free', flash),
        )

    @staticmethod
    def _pages_of(draw, rows):
        """Group the rows into pages that fit under the header.

        Each row is (label, value, value width, wrapped): a value that
        does not fit next to its label goes on the line below.
        """
        pages = [[]]
        y = 96
        for label, value in rows:
            width = draw.bounding_box(value)[0]
            wrapped = draw.bounding_box(label)[0] + width > 216 - 16
            height = 44 if wrapped else 24
            # The row's last line must end above the bottom of the display
            if y + height - 24 + 18 > 240:
                pages.append([])
                y = 96
            pages[-1].append((label, value, width, wrapped))
            y += height
        return pages

    def _draw(self):
        """Draw the display from scratch."""
        draw = wasp.watch.drawable
        hi = wasp.system.theme('bright')
        lo = wasp.system.theme('mid')
        board, rows = self._facts()
        draw.fill()

        draw.set_color(hi)
        draw.set_font(fonts.sans24)
        draw.string('wasp-os', 0, 8, width=240)
        draw.set_font(fonts.sans18)
        draw.string(VERSION, 0, 42, width=240)
        draw.set_color(lo)
        draw.string(board, 0, 64, width=240)

        # Measured in the font the rows use, set just above
        pages = self._pages_of(draw, rows)
        self._pages = len(pages)
        self._page %= self._pages

        # Values right aligned, clear of the scroll indicator
        y = 96
        for label, value, width, wrapped in pages[self._page]:
            draw.set_color(lo)
            draw.string(label, 8, y)
            if wrapped:
                y += 20
            draw.set_color(hi)
            draw.string(value, 216 - width, y)
            y += 24
        self._scroll.draw()
