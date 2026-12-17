# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Enabling applications with the Software app."""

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
