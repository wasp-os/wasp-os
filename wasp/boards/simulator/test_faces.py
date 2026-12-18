# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Choosing a watch face with the Faces app."""

import appregistry
import wasp
from apps.user.faces import FacesApp

def test_leaving_at_once_keeps_the_face(monkeypatch):
    saved = {}
    monkeypatch.setattr(wasp.system, 'save_settings', saved.update)
    monkeypatch.setattr(wasp.system, 'quick_ring', list(wasp.system.quick_ring))
    module, label = appregistry.faces_list[-1]
    wasp.system.register('{}.{}App'.format(module, label), watch_face=True)

    app = FacesApp()
    app.foreground()
    app.background()
    assert saved['face'] == '{}.{}App'.format(module, label)
    assert type(wasp.system.quick_ring[0]).__name__ == label + 'App'
