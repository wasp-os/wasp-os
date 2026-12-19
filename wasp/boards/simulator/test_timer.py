# SPDX-License-Identifier: LGPL-3.0-or-later
"""The timer app shows its ringing screen wherever it goes off."""

import pytest
import wasp
from apps.timer import TimerApp


@pytest.fixture
def timer():
    app = TimerApp()
    yield app
    wasp.system.cancel_alarm(app.current_alarm, app._alert)
    wasp.system.switch(wasp.system.quick_ring[0])


def ringing_drawn(app, monkeypatch):
    drawn = []
    monkeypatch.setattr(app, '_draw', lambda: drawn.append(app.state))
    app._alert()
    return drawn


def test_rings_in_the_foreground(timer, monkeypatch):
    wasp.system.switch(timer)
    timer._start()
    assert ringing_drawn(timer, monkeypatch) == [2]


def test_rings_from_another_app(timer, monkeypatch):
    timer._start()
    assert wasp.system.app is not timer
    assert ringing_drawn(timer, monkeypatch) == [2]
    assert wasp.system.app is timer
