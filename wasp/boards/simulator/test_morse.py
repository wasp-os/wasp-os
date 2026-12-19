# SPDX-License-Identifier: LGPL-3.0-or-later
"""Morse keeps the text above the input line, however many new lines."""

import os
import wasp
from apps.morse import MorseApp


def test_new_lines_scroll():
    app = MorseApp()
    app.foreground()
    for _ in range(20):
        app.swipe((wasp.EventType.RIGHT, 0, 0))
    assert len(app.text) <= 7
    app.background()
    os.remove('morse.txt')
