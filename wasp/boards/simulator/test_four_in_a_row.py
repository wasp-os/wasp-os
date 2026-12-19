# SPDX-License-Identifier: LGPL-3.0-or-later
"""Four in a row ends a game that fills the board without a winner."""

import wasp
from apps.four_in_a_row import FourInARowApp

# A full board, top row first, with four in a row for neither side
DRAWN = ('PPCCPCP',
         'PCPCPPP',
         'PPCPCCC',
         'CCCPCPC',
         'PCCPPPC',
         'CPPCCCP')


def test_full_board_is_a_draw(monkeypatch):
    monkeypatch.setattr(wasp.watch.time, 'sleep', lambda s: None)
    app = FourInARowApp()
    app.foreground()
    app.swipe((wasp.EventType.DOWN, 120, 120))
    app.bPLAY = app.bCOMP = 0
    for y, row in enumerate(reversed(DRAWN)):
        for x, piece in enumerate(row):
            if (x, y) == (0, 5):
                continue
            bit = 1 << (y * 8 + x)
            if piece == 'P':
                app.bPLAY |= bit
            else:
                app.bCOMP |= bit
    app.low = bytearray([5, 6, 6, 6, 6, 6, 6])
    app.x = 0

    app.swipe((wasp.EventType.DOWN, 120, 120))
    assert app.result == 'DRAW'
    app.foreground()
    app.swipe((wasp.EventType.DOWN, 120, 120))
    assert app.ngame[app.level.value] == 1
