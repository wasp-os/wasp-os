# SPDX-License-Identifier: LGPL-3.0-or-later
"""The 15 puzzle: sliding by tap and swipe, and noticing a solved board."""

import pytest
import wasp
from apps.puzzle15 import Puzzle15App

SOLVED = [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 0]]


def centre(row, col):
    """The screen position of the middle of a cell."""
    return 8 + col * 58 + 25, 8 + row * 58 + 25


@pytest.fixture
def app():
    app = Puzzle15App()
    app.foreground()
    return app


def tap(app, row, col):
    x, y = centre(row, col)
    app.touch((wasp.EventType.TOUCH, x, y))


def test_tap_next_to_gap_moves(app):
    tile = app._board[3][2]
    tap(app, 3, 2)
    assert app._board[3][3] == tile
    assert (app._empty_row, app._empty_col) == (3, 2)
    assert app._move_count == 1
    assert app._state == 0


def test_tap_slides_a_column(app):
    column = [app._board[r][3] for r in range(3)]
    tap(app, 0, 3)
    assert [app._board[r][3] for r in range(1, 4)] == column
    assert app._board[0][3] == 0
    assert app._move_count == 3


def test_tap_elsewhere_asks_to_restart(app):
    tap(app, 0, 0)
    assert app._state == 1
    board = [row[:] for row in app._board]
    x, y = 165, 162
    app.touch((wasp.EventType.TOUCH, x, y))   # No
    assert app._state == 0
    assert app._board == board


def test_tap_on_gap_does_nothing(app):
    tap(app, 3, 3)
    assert app._state == 0
    assert app._move_count == 0


@pytest.mark.parametrize('direction, empty', (
        (wasp.EventType.RIGHT, (3, 2)),
        (wasp.EventType.DOWN, (2, 3)),
        (wasp.EventType.LEFT, (3, 3)),
        (wasp.EventType.UP, (3, 3))))
def test_swipe(app, direction, empty):
    app.swipe((direction, 120, 120))
    assert (app._empty_row, app._empty_col) == empty


def test_solving_asks_for_a_new_game(app):
    app._board = [row[:] for row in SOLVED]
    app._board[3][2], app._board[3][3] = 0, 15
    app._empty_row, app._empty_col = 3, 2
    app.swipe((wasp.EventType.LEFT, 120, 120))
    assert app._board == SOLVED
    assert app._state == 1
    app.touch((wasp.EventType.TOUCH, 55, 162))   # Yes
    assert app._state == 0
    assert app._move_count == 0
    assert app._board != SOLVED


def test_boards_are_solvable():
    app = Puzzle15App()
    for _ in range(50):
        app._start_game()
        tiles = [n for row in app._board for n in row if n]
        inversions = sum(a > b for i, a in enumerate(tiles) for b in tiles[i + 1:])
        assert sorted(tiles) == list(range(1, 16))
        assert inversions % 2 == 0
