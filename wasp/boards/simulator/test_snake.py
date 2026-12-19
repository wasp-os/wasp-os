# SPDX-License-Identifier: LGPL-3.0-or-later
"""Snake keeps every part of its body on the screen."""

import pytest
import wasp
from apps.snake import SnakeApp


@pytest.fixture
def screen(monkeypatch):
    """The 15x15 squares as drawn: True for white, False for erased."""
    draw = wasp.watch.drawable
    squares = {}
    fill = draw.fill

    def record(bg=None, x=0, y=0, w=None, h=None):
        if (w, h) == (15, 15) and bg == 0:
            squares[(x, y)] = False
        elif (w, h) == (13, 13) and bg == 0xffff:
            squares[(x - 1, y - 1)] = True
        elif w is None and h is None:
            squares.clear()
        fill(bg, x, y, w, h)
    monkeypatch.setattr(draw, 'fill', record)
    return squares


def shown(app, screen):
    return all(screen.get(tuple(part)) for part in app.snake.body)


def test_body_stays_on_screen(screen):
    app = SnakeApp()
    app.foreground()
    app.food = [135, 120]
    app.swipe((wasp.EventType.RIGHT, 0, 0))
    for _ in range(4):
        app.update()
        assert shown(app, screen)
    assert len(app.snake.body) == 2

    app.foreground()
    assert shown(app, screen)


def test_no_turning_back():
    app = SnakeApp()
    app.snake.body = [[105, 120], [120, 120]]
    app.snake.set_dir(15, 0)
    app.swipe((wasp.EventType.LEFT, 0, 0))
    assert app.snake.xdir == 15


def test_food_not_on_snake():
    app = SnakeApp()
    app.snake.body = [[x * 15, y * 15] for x in range(16) for y in range(16)][1:]
    app.food_location()
    assert app.food == [0, 0]
