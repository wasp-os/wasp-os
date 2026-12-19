# SPDX-License-Identifier: LGPL-3.0-or-later
"""Sports counts steps across midnight and shows them on return."""

import wasp
from apps.sports import SportsApp


class Accel:
    steps = 0


def test_steps_past_midnight(monkeypatch):
    accel = Accel()
    monkeypatch.setattr(wasp.watch, 'accel', accel)
    shown = []
    draw = wasp.watch.drawable
    string = draw.string
    monkeypatch.setattr(draw, 'string', lambda s, *args, **kwargs:
                        (shown.append(s), string(s, *args, **kwargs)))
    app = SportsApp()
    app.foreground()
    accel.steps = 5000
    app.press(wasp.EventType.HOME, True)
    accel.steps = 5100
    app.tick(1)
    assert app._steps == 100

    accel.steps = 40   # reset at midnight
    app.tick(1)
    assert app._steps == 140

    shown.clear()
    app.tick(1)
    assert '140' not in shown
    app.foreground()
    app.tick(1)
    assert '140' in shown
