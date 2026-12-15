# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

import ble

connected = ble.repl_connected

def bluetooth(on=None):
    """Get or set whether hosts can find the console; off also hangs up."""
    if on is not None:
        try:
            ble.repl_advertise(on)
            if not on:
                ble.repl_disconnect()
        except OSError as e:
            # Report it; the return value shows what took effect
            sys.print_exception(e)
    return ble.repl_advertise()
