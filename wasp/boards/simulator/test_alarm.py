# SPDX-License-Identifier: LGPL-3.0-or-later
"""The ringing alarm: "Stop" stops it, anywhere else snoozes."""

import os
import wasp
from apps.alarm import AlarmApp


def test_stop():
    system = wasp.system
    app = AlarmApp()
    system.switch(app)
    app._alert()
    app.touch((wasp.EventType.TOUCH, 15, 120))
    assert system.app is not app
    assert not [t for t, action in system._alarms if action == app._alert]
    os.remove('alarms.txt')
