# SPDX-License-Identifier: LGPL-3.0-or-later
"""2048 past the 2048 tile, and the end of a game."""

import wasp
from apps.play2048 import Play2048App


def test_merge_past_2048():
    app = Play2048App()
    app.foreground()
    app._board = [[11, 11, 0, 0], [0] * 4, [0] * 4, [0] * 4]
    app._draw()
    app.swipe((wasp.EventType.LEFT, 120, 120))
    assert app._board[0][0] == 12


def test_game_over():
    app = Play2048App()
    app.foreground()
    # After the move the new tile fills the last gap, with no pairs left
    app._board = [[0, 2, 3, 4], [3, 4, 5, 6], [4, 5, 6, 7], [5, 6, 7, 8]]
    app._draw()
    app.swipe((wasp.EventType.LEFT, 120, 120))
    assert app._board[0] == [2, 3, 4, 1]
    assert app._state == 1


def test_not_stuck():
    app = Play2048App()
    app._board = [[2, 3, 4, 1], [3, 4, 5, 6], [4, 5, 6, 7], [5, 6, 7, 7]]
    assert not app._stuck()
    app._board[3][3] = 0
    assert not app._stuck()
