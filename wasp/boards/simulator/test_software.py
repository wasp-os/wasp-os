# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Enabling applications with the Software app."""

import json
import sys

import pytest

import wasp
from apps.system.software import SoftwareApp

@pytest.fixture
def software(tmp_path, monkeypatch):
    """The Software app, with one good and one broken uploaded app."""
    uploads = tmp_path / 'apps'
    uploads.mkdir()
    (uploads / 'good_upload.py').write_text(
        'class GoodUploadApp():\n    NAME = "Good"\n')
    (uploads / 'bad_upload.py').write_text(
        'class BadUploadApp():\n'
        '    def __init__(self):\n        raise MemoryError()\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(uploads))
    monkeypatch.setattr(sys, 'print_exception', lambda *args: None, raising=False)
    monkeypatch.setattr(wasp.system, 'launcher_ring', [])
    app = SoftwareApp()
    app.foreground()
    return app

def tap(app, module):
    """Tap the checkbox of a module, and return the checkbox."""
    index = [m for m, _ in app.db].index(module)
    app.page = index // 5
    checkbox = app.db[index][1]
    app.touch((wasp.EventType.TOUCH, 120, checkbox._im[1] + 20))
    return checkbox

def test_enable_and_disable(software):
    assert tap(software, 'apps.good_upload').state
    assert [a.NAME for a in wasp.system.launcher_ring] == ['Good']
    assert not tap(software, 'apps.good_upload').state
    assert not wasp.system.launcher_ring

def test_an_app_that_cannot_load_is_unticked(software):
    assert not tap(software, 'apps.bad_upload').state
    assert not wasp.system.launcher_ring

def test_an_uploaded_app_that_is_now_built_in(tmp_path, monkeypatch):
    # Enabled from /flash/apps before an update that includes the app
    (tmp_path / 'settings.json').write_text(json.dumps(
        {'apps': ['apps.music_player.MusicPlayerApp']}))
    monkeypatch.chdir(tmp_path)
    system = wasp.Manager()
    system.register_defaults()
    system._load_settings()
    classes = [type(a) for a in system.launcher_ring]
    modules = {c.__name__: c.__module__ for c in classes}
    assert modules['MusicPlayerApp'] == 'apps.user.music_player'
    assert 'TimerApp' not in modules

def test_the_list_is_sorted(software):
    labels = [checkbox.label for _, checkbox in software.db]
    assert labels == sorted(labels, key=str.lower)
    assert 'BadUpload' in labels and 'GoodUpload' in labels
    # Five to a page, from the top
    assert [c._im[1] for _, c in software.db[:6]] == [0, 40, 80, 120, 160, 0]
