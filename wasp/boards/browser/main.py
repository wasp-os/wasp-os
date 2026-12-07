# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Start wasp-os in the browser. The page calls tick() on a timer."""

import sys
import wasp

from machine import Pin, touch

from apps.system.pager import CrashApp, PagerApp

wasp.system.secondary_init()

# The page's "Keep the display on": the blank timer is reset on every tick,
# as a touch would, so the watch never goes to sleep
_keep_on = True


def tick():
    # The body of System.run()'s loop, which cannot run here: the page must
    # get control back between ticks. The watchdog runs regardless, as the
    # RTC interrupt does on the watch; its Hang exception lands in the
    # same handler as on the watch, where it interrupts the stuck code.
    try:
        wasp.watch.watchdog()
        if not wasp.watch.hung:
            if _keep_on and wasp.system.sleep_at:
                wasp.system.keep_awake()
            wasp.system._tick()
    except MemoryError:
        wasp.system.switch(PagerApp('Your watch is low on memory.'))
    except Exception as e:
        sys.print_exception(e)
        wasp.system.switch(CrashApp(e))


def button(pressed):
    Pin.pins['BUTTON'].value(pressed)


def charge(on):
    wasp.watch.battery.powered = bool(on)


def voltage(mv):
    wasp.watch.battery.mv = int(mv)


def step():
    wasp.watch.accel.step()


def hang(hard):
    wasp.watch.hang(bool(hard))


def keep_on(on):
    global _keep_on
    _keep_on = bool(on)
