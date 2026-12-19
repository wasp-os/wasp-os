# SPDX-License-Identifier: LGPL-3.0-or-later
"""The level's bubble stays on the screen however far it is tilted."""

import pytest
import wasp
from apps.level import LevelApp


@pytest.mark.parametrize('xyz', ((2000, 2000, 0), (-2000, -2000, 0)))
def test_bubble_on_screen(monkeypatch, xyz):
    monkeypatch.setattr(wasp.watch.accel, 'accel_xyz', lambda: xyz)
    fills = []
    draw = wasp.watch.drawable
    fill = draw.fill
    def record(bg=None, x=0, y=0, w=None, h=None):
        fills.append((x, y, w, h))
        fill(bg, x, y, w, h)
    monkeypatch.setattr(draw, 'fill', record)
    app = LevelApp()
    app.foreground()
    app.tick(1)
    for x, y, w, h in fills:
        if w is not None:
            assert 0 <= x and x + w <= 240 and 0 <= y and y + h <= 240
