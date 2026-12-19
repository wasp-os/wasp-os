# SPDX-License-Identifier: LGPL-3.0-or-later
"""The Self Test runs a test once for each press of the button."""

import wasp
from apps.test import TestApp


def test_alarm_once():
    app = TestApp()
    app.test = 'Alarm'
    app.press(wasp.EventType.HOME, True)
    app.press(wasp.EventType.HOME, False)
    alarms = [t for t, action in wasp.system._alarms if action == app._alarm]
    for t in alarms:
        wasp.system.cancel_alarm(t, app._alarm)
    assert len(alarms) == 1
