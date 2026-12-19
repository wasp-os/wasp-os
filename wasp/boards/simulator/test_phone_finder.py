# SPDX-License-Identifier: LGPL-3.0-or-later
"""The phone finder still shows the phone ringing after leaving."""

import wasp
from apps.phone_finder import PhoneFinderApp


def test_ringing_kept(monkeypatch):
    monkeypatch.setattr('apps.phone_finder.send_cmd', lambda cmd: None)
    app = PhoneFinderApp()
    app.foreground()
    app.touch((wasp.EventType.TOUCH, 120, 150))
    assert app.ring_btn.state
    app.background()
    app.foreground()
    assert app.ring_btn.state
