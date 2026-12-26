# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen
"""Bluetooth pairing with a PIN

The ble module pairs with a host, which types in the PIN this module
shows, and keeps the bonds this module stores. Other records the ble
module queues go to the handler given to start().
"""

import ble
import fonts
import wasp
import widgets

_BONDS = 'bonds'
_BOND_SIZE = 52
_BOND_SLOTS = 4
# How long the PIN stays up: as long as a host waits for it
_PIN_SECONDS = 30

_bonds = bytearray(_BOND_SIZE * _BOND_SLOTS)
_pin_app = None
_handler = None
lesc = None     # Whether the last pairing used LE Secure Connections


class PinApp():
    """Shows the PIN a host asks to pair with, until pairing ends.

    The button, Cancel or half a minute without the PIN hangs up on the
    host: it can ask again straight away.
    """
    NAME = 'Pairing'

    def __init__(self, pin):
        self.pin = pin
        self._left = _PIN_SECONDS
        self._cancel = widgets.Button(40, 192, 160, 44, 'Cancel')

    def foreground(self):
        draw = wasp.watch.drawable
        draw.fill()
        draw.set_color(wasp.system.theme('bright'))
        draw.set_font(fonts.sans24)
        draw.string('Bluetooth PIN', 0, 30, width=240)
        draw.set_font(fonts.sans36)
        draw.string(self.pin, 0, 72, width=240)
        draw.set_font(fonts.sans18)
        draw.string('Type it on the', 0, 128, width=240)
        draw.string('other device', 0, 152, width=240)
        self._cancel.draw()
        draw.reset()
        wasp.system.request_event(wasp.EventMask.TOUCH | wasp.EventMask.BUTTON)
        wasp.system.request_tick(1000)

    def tick(self, ticks):
        self._left -= ticks
        if self._left <= 0:
            cancel()
        else:
            wasp.system.keep_awake()

    def press(self, button, state):
        if state:
            cancel()
        return False

    def touch(self, event):
        if self._cancel.touch(event):
            cancel()


def cancel():
    """Hang up on the host that is pairing, and leave the PIN screen."""
    global _pin_app
    if hasattr(ble, 'pair_cancel'):
        ble.pair_cancel()
    if _pin_app and wasp.system.app is _pin_app:
        wasp.system.navigate(wasp.EventType.HOME)
    _pin_app = None


def _pairing(pin):
    global _pin_app
    _pin_app = PinApp(pin)
    wasp.system.wake()
    wasp.system.switch(_pin_app)
    wasp.watch.vibrator.pulse(ms=wasp.system.notify_duration)


def _paired(status, secure):
    global _pin_app, lesc
    lesc = bool(secure)
    if status == 0:
        with open(_BONDS, 'wb') as f:
            f.write(_bonds)
    if _pin_app and wasp.system.app is _pin_app:
        wasp.system.navigate(wasp.EventType.HOME)
    _pin_app = None


def _event(_):
    buf = ble.pair_read()
    i = 0
    while i + 2 <= len(buf):
        tag = buf[i]
        d = buf[i + 2:i + 2 + buf[i + 1]]
        i += 2 + buf[i + 1]

        if tag == 80:                        # 'P' PIN to show
            _pairing(str(d, 'ascii'))
        elif tag == 65:                      # 'A' pairing done
            _paired(d[0], d[1])
        elif _handler:
            _handler(tag, d)
    if _handler:
        _handler(None, None)


def forget():
    """Drop all bonds: each host must pair again."""
    for i in range(len(_bonds)):
        _bonds[i] = 0
    try:
        import os
        os.remove(_BONDS)
    except OSError:
        pass


def start(handler=None, queue=128):
    """Load the bonds and take pairing events.

    handler(tag, data) gets the other records, then handler(None, None)
    after each batch; queue is the size of the record queue in bytes.
    """
    global _handler
    if not hasattr(ble, 'pair'):    # The simulator
        return
    _handler = handler
    try:
        with open(_BONDS, 'rb') as f:
            b = f.read()
        if len(b) == len(_bonds):   # Else bonds from an older format
            _bonds[:] = b
    except OSError:
        pass
    ble.pair(_event, bytearray(queue), _bonds)
