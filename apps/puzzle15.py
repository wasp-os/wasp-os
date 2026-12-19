# SPDX-License-Identifier: MIT
# Copyright (C) 2023 Eloi Torrents
"""Puzzle 15
~~~~~~~~~~~~

A popular sliding block puzzle game. Swipe to slide a tile into the
gap, or tap a tile in the same row or column as the gap to slide it
there. Tap any other tile to start a new game.

    .. figure:: res/screenshots/Puzzle15App.png
        :width: 179

        Screenshot of the 15 puzzle application
"""

import wasp
import widgets
import random
import fonts
from micropython import const

_FONT = fonts.sans24
_GRID_SIZE = const(4)
_GRID_PADDING = const(8)
_GRID_BACKGROUND = const(0x942F)
_EMPTY_BACKGROUND = const(0x9CB1)
_CELL_BACKGROUND = const(0xEF19)
_CELL_FOREGROUND = const(0x736C)

_SCREEN_SIZE = const(240)
_CELL_SIZE = const((_SCREEN_SIZE - (_GRID_PADDING * (_GRID_SIZE + 1))) // _GRID_SIZE)

# 2-bit RLE, 96x64, generated from res/icons/puzzle_15_icon.png, 566 bytes
icon = (
    b'\x02'
    b'`@'
    b'\x10\xbf\x01 \xbf\x01 \xbf\x01 \x83@\xfaM\x82M'
    b'\x82M\x82M\x83 \x83M\x82M\x82M\x82M\x83 '
    b'\x83M\x82M\x82M\x82M\x83 \x83M\x82M\x82M'
    b'\x82M\x83 \x83M\x82M\x82M\x82M\x83 \x83M'
    b'\x82M\x82M\x82M\x83 \x83M\x82M\x82M\x82M'
    b'\x83 \x83M\x82M\x82M\x82M\x83 \x83M\x82M'
    b'\x82M\x82M\x83 \x83M\x82M\x82M\x82M\x83 '
    b'\x83M\x82M\x82M\x82M\x83 \x83M\x82M\x82M'
    b'\x82M\x83 \x83M\x82M\x82M\x82M\x83 \xbf\x01'
    b' \xbf\x01 \x83M\x82M\x82M\x82M\x83 \x83M'
    b'\x82M\x82M\x82M\x83 \x83M\x82M\x82M\x82M'
    b'\x83 \x83M\x82M\x82M\x82M\x83 \x83M\x82M'
    b'\x82M\x82M\x83 \x83M\x82M\x82M\x82M\x83 '
    b'\x83M\x82M\x82M\x82M\x83 \x83M\x82M\x82M'
    b'\x82M\x83 \x83M\x82M\x82M\x82M\x83 \x83M'
    b'\x82M\x82M\x82M\x83 \x83M\x82M\x82M\x82M'
    b'\x83 \x83M\x82M\x82M\x82M\x83 \x83M\x82M'
    b'\x82M\x82M\x83 \xbf\x01 \xbf\x01 \x83M\x82M'
    b'\x82M\x82M\x83 \x83M\x82M\x82M\x82M\x83 '
    b'\x83M\x82M\x82M\x82M\x83 \x83M\x82M\x82M'
    b'\x82M\x83 \x83M\x82M\x82M\x82M\x83 \x83M'
    b'\x82M\x82M\x82M\x83 \x83M\x82M\x82M\x82M'
    b'\x83 \x83M\x82M\x82M\x82M\x83 \x83M\x82M'
    b'\x82M\x82M\x83 \x83M\x82M\x82M\x82M\x83 '
    b'\x83M\x82M\x82M\x82M\x83 \x83M\x82M\x82M'
    b'\x82M\x83 \x83M\x82M\x82M\x82M\x83 \xbf\x01'
    b' \xbf\x01 \x83M\x82M\x82M\x82\x80\x81\x8d\xc0\xdb'
    b'\xc3 \xc3M\xc2M\xc2M\xc2\x8d\xc3 \xc3M\xc2M'
    b'\xc2M\xc2\x8d\xc3 \xc3M\xc2M\xc2M\xc2\x8d\xc3 '
    b'\xc3M\xc2M\xc2M\xc2\x8d\xc3 \xc3M\xc2M\xc2M'
    b'\xc2\x8d\xc3 \xc3M\xc2M\xc2M\xc2\x8d\xc3 \xc3M'
    b'\xc2M\xc2M\xc2\x8d\xc3 \xc3M\xc2M\xc2M\xc2\x8d'
    b'\xc3 \xc3M\xc2M\xc2M\xc2\x8d\xc3 \xc3M\xc2M'
    b'\xc2M\xc2\x8d\xc3 \xc3M\xc2M\xc2M\xc2\x8d\xc3 '
    b'\xc3M\xc2M\xc2M\xc2\x8d\xc3 \xff\x01 \xff\x01 '
    b'\xff\x01\x10'
)

class Puzzle15App():
    """Let's solve the 15 puzzle."""
    NAME = '15'
    ICON = icon

    def __init__(self):
        """Initialize the application."""
        self._board = None
        self._state = 0
        self._confirmation_view = None

    def foreground(self):
        """Activate the application."""
        wasp.system.request_event(wasp.EventMask.TOUCH |
                                  wasp.EventMask.SWIPE_UPDOWN |
                                  wasp.EventMask.SWIPE_LEFTRIGHT)

        self._state = 0
        if not self._board:
            self._start_game()
        self._draw()

    def touch(self, event):
        """Notify the application of a touchscreen touch event."""
        if self._state == 0:
            row = _cell(event[2])
            col = _cell(event[1])
            if row == self._empty_row and col == self._empty_col:
                return
            if row == self._empty_row:
                self._slide(0, 1 if col > self._empty_col else -1,
                            abs(col - self._empty_col))
            elif col == self._empty_col:
                self._slide(1 if row > self._empty_row else -1, 0,
                            abs(row - self._empty_row))
            else:
                self._ask('Restart game?')
        elif self._confirmation_view.touch(event):
            if self._confirmation_view.value:
                self._start_game()
            self._state = 0
            self._draw()

    def swipe(self, event):
        """Notify the application of a touchscreen swipe event."""
        if self._state != 0:
            return
        # The tile on the far side of the gap moves the way of the swipe
        if event[0] == wasp.EventType.LEFT:
            self._slide(0, 1, 1)
        elif event[0] == wasp.EventType.RIGHT:
            self._slide(0, -1, 1)
        elif event[0] == wasp.EventType.UP:
            self._slide(1, 0, 1)
        elif event[0] == wasp.EventType.DOWN:
            self._slide(-1, 0, 1)

    def _slide(self, d_row, d_col, count):
        """Move count tiles into the gap, starting next to it."""
        draw = wasp.watch.drawable
        b = self._board
        for _ in range(count):
            row, col = self._empty_row, self._empty_col
            r, c = row + d_row, col + d_col
            if not (0 <= r < _GRID_SIZE and 0 <= c < _GRID_SIZE):
                return
            b[row][col], b[r][c] = b[r][c], 0
            self._empty_row, self._empty_col = r, c
            self._move_count += 1
            self._update(draw, row, col)
            self._update(draw, r, c)
        if self._solved():
            self._ask('Play again?')
            draw = wasp.watch.drawable
            draw.set_font(fonts.sans18)
            draw.string('Solved in {} moves'.format(self._move_count),
                        0, 20, 240)

    def _ask(self, message):
        """Show a yes/no question; yes starts a new game."""
        if not self._confirmation_view:
            self._confirmation_view = widgets.ConfirmationView()
        self._confirmation_view.draw(message)
        self._state = 1

    def _solved(self):
        """Check whether the tiles are in order with the gap last."""
        n = 1
        for row in self._board:
            for num in row:
                if num != n % (_GRID_SIZE * _GRID_SIZE):
                    return False
                n += 1
        return True

    def _draw(self):
        """Draw the display from scratch."""
        draw = wasp.watch.drawable
        draw.fill(_GRID_BACKGROUND)
        draw.set_font(_FONT)
        for row in range(_GRID_SIZE):
            for col in range(_GRID_SIZE):
                self._update(draw, row, col)

    def _update(self, draw, row, col):
        """Update the specified cell of the application display."""
        x = _GRID_PADDING + (col * (_CELL_SIZE + _GRID_PADDING))
        y = _GRID_PADDING + (row * (_CELL_SIZE + _GRID_PADDING))
        if self._board[row][col] != 0:
            draw.set_color(_CELL_FOREGROUND, _CELL_BACKGROUND)
            draw.fill(_CELL_BACKGROUND, x, y, _CELL_SIZE, _CELL_SIZE)
            draw.string(str(self._board[row][col]), x,
                        y + (_CELL_SIZE - _FONT.height()) // 2, _CELL_SIZE)
        else:
            draw.fill(_EMPTY_BACKGROUND, x, y, _CELL_SIZE, _CELL_SIZE)

    def _start_game(self):
        """Start a new game."""
        self._board = self._create_board()
        self._empty_row = _GRID_SIZE - 1
        self._empty_col = _GRID_SIZE - 1
        self._move_count = 0

    def _get_invCount(self, board):
        """Count inversion count.
        https://www.geeksforgeeks.org/check-instance-15-puzzle-solvable/"""
        num_list = [num for row in board for num in row]
        inv_count = 0
        for i, num1 in enumerate(num_list[:-2]):
            for num2 in num_list[i+1:-1]:
                if num1 > num2:
                    inv_count += 1
        return inv_count

    def _getNum(self, v):
        """return the next random number"""
        n = len(v)
        idx = random.randint(0, n-1)
        num, v[idx] = v[idx], v[n-1]
        v.pop()
        return num

    def _create_board(self):
        """Create a new GRID_SIZE x GRID_SIZE board."""
        board = [[0] * _GRID_SIZE for _ in range(_GRID_SIZE)]
        v = list(range(1, _GRID_SIZE * _GRID_SIZE))
        for i in range(_GRID_SIZE):
            for j in range(_GRID_SIZE):
                if i != _GRID_SIZE - 1 or j != _GRID_SIZE - 1:
                    board[i][j] = self._getNum(v)
        # Ensure solvability
        if self._get_invCount(board) % 2 == 1:
            board[-1][-3], board[-1][-2] = board[-1][-2], board[-1][-3]
        return board


def _cell(pos):
    """The row or column of a touch position."""
    return min(max(pos - _GRID_PADDING // 2, 0) // (_CELL_SIZE + _GRID_PADDING),
               _GRID_SIZE - 1)
